'use strict'
// See which plants of a farm are ripe, cut those and plant again. Which field to work on, and from where, is decided by the planner.
const {Vec3} = require('vec3')
const {is, current} = require('./knowledge.cjs')
const {classify} = require('./terrain.cjs')
const {settle} = require('./bag.cjs')
const reach = 32 // How far a field is looked at.
const arm = 4
const eye = bot => bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0)
const crop = name => { const all = current().crops; if (!Object.hasOwn(all,name)) throw Error('invalid-command'); return all[name] }
const array = p => [p.x,p.y,p.z]
const held = (bot,name) => bot.inventory.items().filter(i => i.name === name).reduce((n,i) => n+i.count,0)

// Plants have no body, so only walls and ground hide what is behind them.
function visible(bot, p) {
  const from = eye(bot), way = p.offset(.5,.3,.5).minus(from), far = way.norm()
  const hit = far < .1 ? null : bot.world?.raycast(from,way.normalize(),far)
  return !hit || !!hit.position?.equals(p) // Fruit has a body of its own.
}

const sides = [[1,0,'west'],[-1,0,'east'],[0,1,'north'],[0,-1,'south']]
const stems = () => Object.values(current().crops).flatMap(rule => rule.stem ? [rule.stem,rule.attached] : [])

// Beside a stem the ground stays free for its fruit.
const kept = (bot, p) => sides.some(([dx,dz]) => stems().includes(bot.blockAt(p.offset(dx,0,dz),false)?.name))
// A stem needs a free place beside it, or it never bears.
const room = (bot, rule, p) => sides.some(([dx,dz]) => {
  const ground = bot.blockAt(p.offset(dx,-1,dz),false)
  return is('open',bot.blockAt(p.offset(dx,0,dz),false)) && (ground?.name === rule.soil || is('stump_soil',ground) && !is('gravity',ground))
})

// Fruit whose stem is gone, in a patch of its kind: on natural ground, and no more than a few steps over fruit like it from a stem.
// Any other one was put there by somebody.
const near = 3, hops = 3
const natural = ['dirt','grass_block','farmland','coarse_dirt','podzol']
function orphan(bot, rule, p) {
  const name = q => bot.blockAt(q,false)?.name, lies = q => natural.includes(name(q.offset(0,-1,0)))
  if (!lies(p)) return false
  let edge = [p]
  const seen = new Set([p.toString()])
  for (let n=0;n<hops;n++) {
    const next = []
    for (const at of edge) for (let x=-near;x<=near;x++) for (let z=-near;z<=near;z++) {
      const q = at.offset(x,0,z), found = name(q)
      if (found === rule.stem || found === rule.attached) return true
      if (found === rule.block && !seen.has(q.toString()) && lies(q)) { seen.add(q.toString()); next.push(q) }
    }
    edge = next
  }
  return false
}

// What can be done at one place: 'ripe' to be cut, 'bare' to be planted, 'growing' to be left alone, or null.
function state(bot, rule, p) {
  const read = dy => bot.blockAt(p.offset(0,dy,0),false), here = read(0)
  if (rule.keep) {
    // A stalk that grows up again from what is left standing.
    if (here?.name !== rule.block) return null
    let below = 0
    while (below <= rule.keep && read(-below-1)?.name === rule.block) below++
    return below === rule.keep ? 'ripe' : below === 0 && read(rule.keep)?.name !== rule.block ? 'growing' : null
  }
  // Fruit on its stem, or left in the patch when its stem was trampled. One that was put somewhere belongs to someone.
  if (rule.stem && here?.name === rule.block) return sides.some(([dx,dz,facing]) => {
    const stem = bot.blockAt(p.offset(dx,0,dz),false)
    return stem?.name === rule.attached && stem.getProperties().facing === facing
  }) || orphan(bot,rule,p) ? 'ripe' : null
  if (read(-1)?.name !== rule.soil) return null
  if (rule.stem && here?.name === rule.stem) return 'growing'
  if (here?.name === rule.block) return Number(here.getProperties?.().age) >= rule.ripe ? 'ripe' : 'growing'
  return is('open',here) && !kept(bot,p) ? 'bare' : null
}

// Places in a field that were trampled: dirt or grass where the rest of the rectangle is still farmland, with water near enough.
// Never close to a stem, because pumpkins and melons need such ground for their fruit.
const whole = .85, least = 8 // So much of a field must still be there, and so many blocks of it.
function trampled(bot) {
  const here = bot.entity.position.floored(), read = (x,y,z) => bot.blockAt(new Vec3(x,y,z),false), soil = new Set(), found = []
  for (let x=-reach;x<=reach;x++) for (let z=-reach;z<=reach;z++) for (let y=-7;y<=5;y++) {
    const p = here.offset(x,y,z)
    if (bot.blockAt(p,false)?.name === 'farmland') soil.add(p.toString())
  }
  const at = (x,y,z) => new Vec3(x,y,z).toString(), seen = new Set()
  const fruit = [...stems(),'pumpkin','melon']
  const near = (x,y,z,far,test) => { for (let i=-far;i<=far;i++) for (let k=-far;k<=far;k++) if (test(read(x+i,y,z+k)?.name)) return true; return false }
  for (const first of soil) {
    if (seen.has(first)) continue
    const field = [first.slice(1,-1).split(',').map(Number)]
    seen.add(first)
    for (const [x,y,z] of field) for (const [dx,dz] of sides) {
      const next = at(x+dx,y,z+dz)
      if (soil.has(next) && !seen.has(next)) { seen.add(next); field.push([x+dx,y,z+dz]) }
    }
    const y = field[0][1], xs = field.map(p => p[0]), zs = field.map(p => p[2]), gaps = []
    const [x0,x1,z0,z1] = [Math.min(...xs),Math.max(...xs),Math.min(...zs),Math.max(...zs)]
    let water = 0
    for (let x=x0;x<=x1;x++) for (let z=z0;z<=z1;z++) {
      const name = read(x,y,z)?.name
      if (name === 'water') water++
      else if (['dirt','grass_block'].includes(name)) gaps.push(new Vec3(x,y+1,z))
    }
    if (field.length < least || field.length < whole*((x1-x0+1)*(z1-z0+1)-water)) continue
    for (const p of gaps) {
      const plant = bot.blockAt(p,false)
      if ((is('open',plant) || classify(plant,'feet') === 'trial' && !plant.name.endsWith('_sapling')) && visible(bot,p) &&
        !near(p.x,p.y,p.z,2,n => fruit.includes(n)) && near(p.x,y,p.z,4,n => n === 'water')) found.push(array(p))
    }
  }
  return found.slice(0,64)
}

// The places for stems in a patch where they stand like the squares of one colour on a chessboard, with a free place for fruit between them.
// `worn` are those that were trampled down to dirt or grass. Without such a pattern nobody can tell where a stem has been.
const few = 6 // So many stems must be left to show it.
function patches(bot, sprouts) {
  const beds = {}, worn = []
  for (const [item,rule] of Object.entries(current().crops)) {
    if (!rule.stem) continue
    const names = [rule.stem,rule.attached], stems = sprouts.filter(([,name]) => names.includes(name)).map(([p]) => p), seen = new Set()
    for (const first of stems) {
      if (seen.has(first)) continue
      const patch = [first]
      seen.add(first)
      for (const p of patch) for (const q of stems) if (!seen.has(q) && q.y === p.y && Math.max(Math.abs(q.x-p.x),Math.abs(q.z-p.z)) <= near) { seen.add(q); patch.push(q) }
      const colour = p => (p.x+p.z) & 1, own = colour(first)
      if (patch.length < few || patch.some(p => colour(p) !== own)) continue
      // As far as the fruit still lies, one block further for its stem.
      const xs = patch.map(p => p.x), zs = patch.map(p => p.z), y = first.y
      let box = [Math.min(...xs),Math.max(...xs),Math.min(...zs),Math.max(...zs)]
      const [x0,x1,z0,z1] = box
      for (let x=x0-near*2;x<=x1+near*2;x++) for (let z=z0-near*2;z<=z1+near*2;z++) {
        const p = new Vec3(x,y,z)
        if (bot.blockAt(p,false)?.name === rule.block && state(bot,rule,p) === 'ripe') box = [Math.min(box[0],x),Math.max(box[1],x),Math.min(box[2],z),Math.max(box[3],z)]
      }
      for (let x=box[0];x<=box[1];x++) for (let z=box[2];z<=box[3];z++) {
        const p = new Vec3(x,y,z), ground = bot.blockAt(p.offset(0,-1,0),false)?.name, plant = bot.blockAt(p,false)
        if (colour(p) !== own || !['dirt','grass_block','farmland'].includes(ground)) continue
        if (names.includes(plant?.name)) { (beds[item] ??= []).push(array(p)); continue }
        if (!is('open',plant) && !(classify(plant,'feet') === 'trial' && !/_sapling$|stem$/.test(plant.name)) || !room(bot,rule,p)) continue
        let wet = false
        for (let i=-4;i<=4 && !wet;i++) for (let k=-4;k<=4 && !wet;k++) wet = [0,1].some(h => bot.blockAt(p.offset(i,h-1,k),false)?.name === 'water')
        if (!wet) continue
        ;(beds[item] ??= []).push(array(p))
        if (ground !== 'farmland' && visible(bot,p)) worn.push(array(p))
      }
    }
  }
  return {beds,worn:worn.slice(0,64)}
}

// Every known crop in sight, with what lies on the ground from it.
function fields(bot) {
  const here = bot.entity.position.floored(), all = Object.entries(current().crops), found = {}, bare = {}, sprouts = [], sprout = stems()
  for (let x=-reach;x<=reach;x++) for (let z=-reach;z<=reach;z++) for (let y=-6;y<=6;y++) {
    const p = here.offset(x,y,z), name = bot.blockAt(p,false)?.name
    if (!name) continue
    if (sprout.includes(name)) sprouts.push([p,name])
    for (const [item,rule] of all) {
      // A bare place shows by its soil, one block further down.
      const at = name === rule.block || name === rule.stem ? p : name === rule.soil ? p.offset(0,1,0) : null
      if (!at || name === rule.soil && !is('open',bot.blockAt(at,false))) continue
      const what = state(bot,rule,at)
      if (!what || !visible(bot,at)) continue
      // Whose turn it is on a bare place is for the planner to say.
      const list = what === 'bare' ? bare[rule.soil] ??= [] : (found[item] ??= {ripe:[],growing:[]})[what]
      if (list.length < 256) list.push(array(at))
      if (what === 'bare') break
    }
  }
  const patch = patches(bot,sprouts)
  return {fields:found,bare,patches:patch.beds,trampled:[...trampled(bot),...patch.worn],drops:fallen(bot,new Set(all.flatMap(([item,rule]) => [item,rule.seed])),reach)}
}

// What lies on the ground nearby, of the wanted kinds.
function fallen(bot, wanted, far=16) {
  const drops = []
  for (const entity of Object.values(bot.entities ?? {})) {
    let stack
    try { stack = entity.getDroppedItem?.() } catch { continue }
    if (!stack || !wanted.has(stack.name) || entity.position.distanceTo(bot.entity.position) > far) continue
    drops.push({name:stack.name,position:array(entity.position).map(n => Math.round(n*100)/100)})
  }
  const away = d => bot.entity.position.distanceTo(new Vec3(...d.position))
  return drops.sort((a,b) => away(a)-away(b)).slice(0,64)
}

// From where he stands, cut what is ripe and plant what is bare. Anything else among the targets is left alone.
// With `clear` nothing is planted again: it grew where another crop belongs.
async function tend(bot, {crop:item,targets,clear=false}, signal, halted=() => false) {
  const rule = crop(item), health = bot.health
  if (!Array.isArray(targets) || !targets.length || targets.length > 32 ||
      !targets.every(p => Array.isArray(p) && p.length === 3 && p.every(Number.isSafeInteger))) throw Error('invalid-command')
  if (bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' || !bot.entity.onGround || bot.currentWindow) throw Error('harvest-precondition')
  const places = targets.map(p => new Vec3(...p)), result = {cut:0,planted:0}
  const near = p => p.offset(.5,.3,.5).distanceTo(eye(bot)) <= arm && visible(bot,p)
  const go = () => {
    signal.throwIfAborted()
    if (bot.health < health) throw Error('health-dropped')
    return !halted()
  }
  for (const p of places) {
    if (!go()) break
    if (state(bot,rule,p) !== 'ripe' || !near(p)) continue
    await bot.lookAt(p.offset(.5,.3,.5),true)
    await bot.dig(bot.blockAt(p,false),'ignore')
    if (bot.blockAt(p,false)?.name !== rule.block) result.cut++
  }
  // What falls can be picked up after half a second. It may hold the seed for the next plant.
  if (result.cut) await bot.waitForTicks(16)
  for (const p of rule.seed && clear !== true ? places : []) {
    if (!go()) break
    if (state(bot,rule,p) !== 'bare' || !near(p) || rule.stem && !room(bot,rule,p)) continue
    const seed = bot.inventory.items().find(i => i.name === rule.seed)
    if (!seed) break
    if (bot.heldItem?.name !== rule.seed) await bot.equip(seed,'hand')
    try { await bot.placeBlock(bot.blockAt(p.offset(0,-1,0),false),new Vec3(0,1,0)) } catch { continue } // Refused by the server. Counted below.
    if (bot.blockAt(p,false)?.name === (rule.stem ?? rule.block)) result.planted++
  }
  await settle(bot)
  signal.throwIfAborted()
  return {...result,seeds:rule.seed ? held(bot,rule.seed) : 0}
}
module.exports = {fields, tend, state, kept, visible, fallen, eye, arm}
