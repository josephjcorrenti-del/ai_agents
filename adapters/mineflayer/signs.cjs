'use strict'
// What the owner's signs say about the chests. A sign on any side of a chest, on top of it or on the wall above it belongs to it.
const {Vec3} = require('vec3')
const {is,current} = require('./knowledge.cjs')
const {settle} = require('./bag.cjs')
const round = ['north','east','south','west'], ways = [[0,-1],[1,0],[0,1],[-1,0]]
const read = (bot,p) => bot.blockAt(p,false)

// Where the other half of a double chest is, or null.
function half(block) {
  const {type,facing} = block.getProperties?.() ?? {}, turn = {left:1,right:3}[type]
  if (!turn || !round.includes(facing)) return null
  const [x,z] = ways[(round.indexOf(facing)+turn)%4]
  return block.position.offset(x,0,z)
}
const halves = block => [block.position,half(block)].filter(Boolean)

const clean = text => text.replace(/[^\x20-\x7e]/g,' ').replace(/ +/g,' ').trim().slice(0,120)
function sides(sign) {
  try { return (sign.getSignText?.() ?? []).filter(s => typeof s === 'string') } catch { return [] } // Somebody else's odd text says nothing.
}
// The signs at this chest, both halves together, also those with nothing on them.
function posted(bot, block) {
  return halves(block).flatMap(p => [
    ...[read(bot,p.offset(0,1,0))].filter(s => /_sign$/.test(s?.name)),
    ...ways.map(([x,z],i) => [read(bot,p.offset(x,0,z)),round[i]])
      .filter(([s,facing]) => /_wall_sign$/.test(s?.name) && s.getProperties().facing === facing).map(([s]) => s)
  ])
}
// What is written on them. Each side of a sign is one text.
const written = (bot, block) => posted(bot,block).flatMap(sides).map(clean).filter(Boolean)

// One thing or a group of things by the name people give it, or null.
function named(bot, name) {
  const {signs,requests} = current().policy, items = bot.registry.itemsByName, own = (o,k) => Object.hasOwn(o,k)
  const near = [name,`${name}s`,name.replace(/s$/,''),name.replace(/es$/,''),name.replace(/ies$/,'y')]
  for (const n of near) {
    if (own(signs.names,n)) return signs.names[n]
    if (own(signs.groups,n)) return n
    if (own(items,n.replaceAll(' ','_'))) return n.replaceAll(' ','_')
    // People also split a word that is one in the game: beet root seeds, cobble stone.
    const apart = Object.keys(items).find(name => name.replaceAll('_','') === n.replaceAll(' ',''))
    if (apart) return apart
  }
  return own(requests.items.crops,name) ? requests.items.crops[name] : null
}
// "private", "unsorted", the names of things and groups, or null when it says anything else as well.
function meaning(bot, text) {
  const {signs} = current().policy
  const said = text.toLowerCase().replace(/[^a-z]+/g,' ').trim().split(' ')
  // To leave a chest alone by mistake does less harm than to open it.
  if (said.some(w => signs.private.includes(w))) return {kind:'private'}
  if (said.some(w => signs.unsorted.includes(w))) return {kind:'unsorted'}
  // The chests of a furnace that hoppers fill and empty.
  for (const [kind,names] of Object.entries(signs.smelter)) if (said.some(w => names.includes(w))) return {kind}
  const words = said.filter(w => !signs.ignore.includes(w)), of = new Set()
  // The longest name first, so that "wheat seeds" are not wheat. Whoever writes "wheat and hay" means both.
  for (let at=0;at<words.length;) {
    let n = Math.min(4,words.length-at), found = null
    while (n && !(found = named(bot,words.slice(at,at+n).join(' ')))) n--
    if (found) of.add(found)
    else if (!signs.links.includes(words[at])) return {kind:null}
    at += n || 1
  }
  return of.size ? {kind:'item',of:[...of].sort()} : {kind:null}
}
// Two signs may say the same. When they say different things, private wins, and otherwise he cannot tell.
function label(bot, block) {
  const texts = [...new Set(written(bot,block))], said = texts.map(t => meaning(bot,t)).filter(m => m.kind)
  const one = said.find(m => m.kind === 'private') ?? (new Set(said.map(m => String(m.of ?? m.kind))).size === 1 ? said[0] : {kind:null})
  return {blocks:halves(block).map(p => [p.x,p.y,p.z]),text:texts.join(' / '),...one}
}
const barred = (bot, block) => is('container',block) && label(bot,block).kind === 'private'

// Every chest around him with what its signs say, also those without one, so that a sign taken away is noticed.
function labels(bot, reach=16) {
  const here = bot.entity.position.floored(), found = new Map()
  for (let x=-reach;x<=reach;x++) for (let z=-reach;z<=reach;z++) for (let y=-4;y<=4;y++) {
    const p = here.offset(x,y,z), block = read(bot,p)
    if (!is('container',block)) continue
    const it = label(bot,block)
    found.set(it.blocks.map(String).sort()[0],it)
  }
  return [...found.values()]
}
// The signs that stand by themselves, and how far he looked. The planner decides whether one names a place.
function boards(bot, far=64, close=16) {
  const here = bot.entity.position.floored(), found = [], columns = bot.world?.getColumns?.()
  // Every loaded piece of the map lists its signs. To look at each block instead takes half a second.
  if (columns) for (const {chunkX,chunkZ,column} of columns) {
    if (Math.max(Math.abs(chunkX*16+8-here.x),Math.abs(chunkZ*16+8-here.z)) > far+8) continue
    for (const at of Object.keys(column.blockEntities ?? {})) {
      const [x,y,z] = at.split(',').map(Number), p = new Vec3(chunkX*16+(x & 15),y,chunkZ*16+(z & 15))
      if (/_sign$/.test(read(bot,p)?.name) && p.distanceTo(here) <= far) found.push(p)
    }
  }
  else for (let x=-close;x<=close;x++) for (let z=-close;z<=close;z++) for (let y=-4;y<=4;y++) if (/_sign$/.test(read(bot,here.offset(x,y,z))?.name)) found.push(here.offset(x,y,z))
  // One at a chest is about the chest.
  const atChest = p => [p.offset(0,-1,0),...ways.flatMap(([x,z]) => [p.offset(x,0,z),p.offset(x,-1,z)])].map(q => read(bot,q)).filter(b => is('container',b))
    .some(b => posted(bot,b).some(s => s.position.equals(p)))
  return {reach:columns ? far : close,signs:found.filter(p => !atChest(p)).map(p => ({position:[p.x,p.y,p.z],text:sides(read(bot,p)).map(clean).filter(Boolean)[0] ?? ''})).filter(s => s.text)}
}
// Hang a sign on a chest that has none, best on its front, and write on it. Only a text that says which items go in, or "unsorted".
// Returns what the sign says then.
async function post(bot, {position,text}, signal) {
  const same = (a,b) => a.kind === b.kind && String(a.of) === String(b.of)
  if (typeof text !== 'string' || text.split('\n').length > 4 || !text.split('\n').every(l => /^[A-Za-z ]{1,15}$/.test(l))) throw Error('invalid-command')
  const wanted = meaning(bot,text.replaceAll('\n',' '))
  if (!['item','unsorted'].includes(wanted.kind)) throw Error('invalid-command')
  const chest = read(bot,new Vec3(...position))
  if (chest?.name !== 'chest') throw Error('chest-changed')
  const item = bot.inventory.items().find(i => /^[a-z_]+_sign$/.test(i.name) && !/hanging/.test(i.name))
  if (posted(bot,chest).length || !item || bot.currentWindow || bot.inventory.selectedItem || !bot.entity.onGround) throw Error('chest-blocked')
  const eye = bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0), front = round.indexOf(chest.getProperties().facing)
  const spots = halves(chest).flatMap(p => ways.map((way,i) => ({p,way,i}))).sort((a,b) => (b.i === front)-(a.i === front))
  const spot = spots.map(({p,way:[x,z],i}) => {
    const face = new Vec3(x,0,z), at = p.plus(face), point = p.offset(.5+x*.4375,.45,.5+z*.4375), way = point.minus(eye)
    if (read(bot,at)?.name !== 'air' || way.x*x+way.z*z >= 0 || way.norm() > 4) return null
    return bot.world?.raycast(eye,way.normalize(),4.5)?.position?.equals(p) && {p,face,at,point,i}
  }).find(Boolean)
  if (!spot) throw Error('placement-blocked-aim')
  await bot.equip(item,'hand')
  await bot.lookAt(spot.point,true)
  // Without sneaking he would open the chest.
  bot.setControlState('sneak',true)
  try {
    await bot.waitForTicks(3)
    signal.throwIfAborted()
    if (bot.heldItem?.name !== item.name) throw Error('chest-blocked')
    try { await bot.placeBlock(read(bot,spot.p),spot.face) } catch { throw Error('chest-blocked') }
  } finally { bot.setControlState('sneak',false) }
  const sign = read(bot,spot.at)
  if (!/_wall_sign$/.test(sign?.name)) throw Error('chest-blocked')
  bot.updateSign(sign,text)
  for (let tick=0;tick<40 && !same(label(bot,read(bot,spot.p)),wanted);tick++) {
    await bot.waitForTicks(1)
    signal.throwIfAborted()
  }
  await settle(bot)
  const says = label(bot,read(bot,spot.p))
  if (!same(says,wanted)) throw Error('chest-blocked')
  return says
}
module.exports = {half,halves,posted,labels,boards,barred,meaning,post}
