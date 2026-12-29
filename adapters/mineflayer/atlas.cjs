'use strict'
// The lie of the land by chunk, in world coordinates. Every column nearby and one ring out, a coarse grid
// two rings out. An i is ice, an f farmland and a d another
// block a little lower than a full one. A small l or c marks a low ceiling, of natural leaves or of something else. Heights are where the feet would be. Only the ground under open sky and trees is reported.
const {Vec3} = require('vec3')
const {classify, sunken} = require('./terrain.cjs')
const {is, current} = require('./knowledge.cjs')
const {wild} = require('./trim.cjs')
const {icy} = require('./glide.cjs')
const span = 24 // Blocks looked at above and below the player.
const wide = 48 // The same for the coarse view of distant chunks.
const wet = b => b?.name === 'water' || b?.name === 'bubble_column' || String(b?.getProperties?.()?.waterlogged) === 'true' ||
  ['seagrass','tall_seagrass','kelp','kelp_plant'].includes(b?.name)

const fruit = block => Object.values(current().crops).some(rule => rule.stem && rule.block === block.name)

// Height, kind and surface block of one column, or null when it is not loaded.
function ground(read, y, span=24) {
  if (!read(y)) return null // Not loaded.
  for (let h=y+span;h>=y-span;h--) {
    const block = read(h)
    if (!block) continue
    if (is('hazard',block)) return [h,'!',block.name]
    if (wet(block)) return [h,'~','water']
    if (is('open',block) || is('leaves',block) || classify(block,'feet') !== 'blocked') continue
    if (is('log',block)) {
      let base = h
      while (base > y-span && !is('open',read(base-1)) && (is('log',read(base-1)) || is('leaves',read(base-1)))) base--
      if (is('open',read(base-1))) { h = base; continue } // A branch, not a trunk.
      // One that lies in the ground or was cut down to the last block can be walked over.
      if (!is('open',read(h+1)) || base !== h && (block.getProperties?.()?.axis ?? 'y') === 'y') return [base,'#',block.name]
    }
    if (fruit(block)) return [h+1,'#',block.name] // Whoever climbs over it comes down on the field and tramples it.
    const ice = icy(block)
    const low = sunken(block)
    if (!ice && !low && classify(block,'floor') !== 'clear') return [h+1,'#',block.name]
    const body = [classify(read(h+1),'feet'),classify(read(h+2),'head')]
    if (is('hazard',read(h+1)) || is('hazard',read(h+2))) return [h+1,'!',read(is('hazard',read(h+1)) ? h+1 : h+2).name]
    const leafy = body.includes('blocked') && [1,2].every(n => classify(read(h+n),'feet') !== 'blocked' || wild(read(h+n)))
    if (ice && !body.includes('blocked')) return [h+1,'i',block.name]
    if (low) return [h+1,body.includes('blocked') ? '#' : is('trampled',block) ? 'f' : 'd',block.name]
    // Two blocks of room are enough to stand in. A step to higher ground needs a third.
    if (!body.includes('blocked') && classify(read(h+3),'feet') === 'blocked') return [h+1,wild(read(h+3)) ? 'l' : 'c',block.name]
    return [h+1,leafy ? 'L' : body.includes('blocked') ? '#' : body.includes('trial') ? 'p' : '.',block.name]
  }
  return [y-span,'v',null] // Nothing but air: a drop.
}

function chunk(bot, cx, cz, ring) {
  const y = Math.floor(bot.entity.position.y), step = ring > 1 ? 4 : 1
  const heights = [], names = new Map()
  let kinds = ''
  for (let z=0;z<16;z+=step) for (let x=0;x<16;x+=step) {
    const at = new Vec3(cx*16+x,0,cz*16+z)
    const found = ground(h => { at.y = h; return bot.blockAt(at,false) },y,ring > 1 ? wide : span)
    heights.push(found ? found[0] : 0)
    kinds += found ? found[1] : '?'
    if (!found?.[2]) continue
    const seen = names.get(found[2])
    if (seen) seen.count++
    else names.set(found[2],{count:1,at:[at.x,'.pLlcifd'.includes(found[1]) || fruit({name:found[2]}) ? found[0]-1 : found[0],at.z]})
  }
  return {chunk:[cx,cz],ring,step,heights,kinds,blocks:Object.fromEntries(names)}
}

// Ores that can be seen from here, wherever they are.
function ores(bot) {
  const eye = bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0), here = bot.entity.position.floored(), found = []
  const wanted = new Set(current().sights)
  for (let x=-16;x<=16;x++) for (let z=-16;z<=16;z++) for (let y=-6;y<=8;y++) {
    const p = here.offset(x,y,z), name = bot.blockAt(p,false)?.name
    if (!wanted.has(name)) continue
    if ([[.5,.5,.5],[.5,.95,.5],[.05,.5,.5],[.95,.5,.5],[.5,.5,.05],[.5,.5,.95]].some(at => {
      const way = p.offset(...at).minus(eye)
      return bot.world?.raycast(eye,way.normalize(),40)?.position?.equals(p)
    })) found.push({name,at:[p.x,p.y,p.z]})
  }
  return found.slice(0,24)
}

// One reader per session. The own chunk is always fresh, others after a while or when coming closer.
function atlas(bot, clock=Date.now) {
  const sent = new Map()
  // `view` is how many rings of chunks to look at. More than two only for charting, which needs the lie of the land.
  return (view=2) => {
    const cx = Math.floor(bot.entity.position.x/16), cz = Math.floor(bot.entity.position.z/16), chunks = []
    const y = bot.entity.position.y
    for (let dx=-view;dx<=view;dx++) for (let dz=-view;dz<=view;dz++) {
      const ring = Math.max(Math.abs(dx),Math.abs(dz)), key = (cx+dx)+','+(cz+dz), last = sent.get(key)
      if (ring && last && last.ring <= ring && clock()-last.time < 60000 && Math.abs(last.y-y) < 12) continue
      const part = chunk(bot,cx+dx,cz+dz,ring)
      if (!/[^?]/.test(part.kinds)) continue
      sent.set(key,{ring,time:clock(),y})
      chunks.push(part)
    }
    return {chunks,sights:ores(bot)}
  }
}
module.exports = {atlas, ground}
