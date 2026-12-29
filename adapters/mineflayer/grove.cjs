'use strict'
// Find room for trees and plant saplings. How many and how far from home is decided by the planner.
const {Vec3} = require('vec3')
const {is, current} = require('./knowledge.cjs')
const {classify} = require('./terrain.cjs')
const {visible, fallen, eye, arm} = require('./crops.cjs')
const {settle} = require('./bag.cjs')
const reach = 14
const spacing = 4 // Trees stand in rows, which also leaves a way between them.
const clear = 2 // Free blocks around a sapling. Leaves of other trees are no hindrance.
const height = 9 // Free blocks above. Taller ones grow lower in less room.
const read = (bot,p) => bot.blockAt(p,false)
const trees = () => current().trees

// Nothing but natural ground, air and small plants close around, and free sky above.
function room(bot, p) {
  if (!trees().soil.includes(read(bot,p.offset(0,-1,0))?.name) || !is('open',read(bot,p))) return false
  for (let y=1;y<height;y++) if (!is('open',read(bot,p.offset(0,y,0)))) return false
  for (let x=-clear;x<=clear;x++) for (let z=-clear;z<=clear;z++) for (let y=-1;y<=1;y++) {
    const b = read(bot,p.offset(x,y,z))
    if (!b || !(is('open',b) || trees().soil.includes(b.name) || is('excavation_stable',b) || y >= 0 && classify(b,'feet') === 'trial' && !Object.hasOwn(trees().saplings,b.name))) return false
  }
  return true
}

// A tree that grew here by itself: a trunk on soil, standing alone, with leaves nobody placed.
function grown(bot, p) {
  const trunk = read(bot,p)
  if (!Object.values(trees().saplings).includes(trunk?.name) || !trees().soil.includes(read(bot,p.offset(0,-1,0))?.name)) return false
  if ([[1,0],[-1,0],[0,1],[0,-1]].some(([x,z]) => is('log',read(bot,p.offset(x,0,z))))) return false
  return leafy(bot,p)
}
function leafy(bot, p) {
  for (let y=2;y<=height;y++) for (let x=-1;x<=1;x++) for (let z=-1;z<=1;z++) {
    const b = read(bot,p.offset(x,y,z))
    if (is('leaves',b) && String(b.getProperties?.().persistent) !== 'true') return true
  }
  return false
}

// Cut the two lowest logs, or with `above` the rest of the trunk. Leaves in the way go first.
async function fell(bot, {target,above=false}, signal, halted=() => false) {
  if (!Array.isArray(target) || target.length !== 3 || !target.every(Number.isSafeInteger) || typeof above !== 'boolean') throw Error('invalid-command')
  const p = new Vec3(...target), health = bot.health, logs = Object.values(trees().saplings)
  if (bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' || !bot.entity.onGround || bot.currentWindow) throw Error('harvest-precondition')
  if (above ? !(read(bot,p)?.name === 'air' && trees().soil.includes(read(bot,p.offset(0,-1,0))?.name) && leafy(bot,p)) : !grown(bot,p)) throw Error('unsafe-target')
  const axe = bot.inventory.items().find(i => i.name.endsWith('_axe'))
  if (axe) await bot.equip(axe,'hand')
  else if (bot.heldItem) await bot.unequip('hand')
  let felled = 0
  // Right beside the trunk the second log hides the lowest one.
  for (const y of above ? [2,3,4,5,6,7,8] : [1,0]) {
    const at = p.offset(0,y,0), middle = at.offset(.5,.5,.5)
    if (!logs.includes(read(bot,at)?.name) || middle.distanceTo(eye(bot)) > 5) continue
    for (let i=0;i<5;i++) {
      signal.throwIfAborted()
      if (bot.health < health) throw Error('health-dropped')
      if (halted()) return felled
      const way = middle.minus(eye(bot)), far = way.norm(), hit = bot.world.raycast(eye(bot),way.normalize(),far+.2)
      const b = hit && read(bot,hit.position)
      if (!b || !(hit.position.equals(at) || is('leaves',b))) break
      await bot.lookAt(hit.position.equals(at) ? middle : hit.position.offset(.5,.5,.5),true)
      try { await bot.dig(b,'ignore') } catch { break } // Out of reach after all. The other logs may still work.
      if (hit.position.equals(at)) { felled += Number(!logs.includes(read(bot,at)?.name)); break }
    }
  }
  await bot.waitForTicks(12) // What falls can be picked up after half a second.
  await settle(bot)
  return felled
}

function grove(bot) {
  const here = bot.entity.position.floored(), plots = [], growing = [], ripe = [], wild = []
  for (let x=-reach;x<=reach;x++) for (let z=-reach;z<=reach;z++) for (let y=-4;y<=4;y++) {
    const p = here.offset(x,y,z)
    if (Object.hasOwn(trees().saplings,read(bot,p)?.name ?? '')) growing.push([p.x,p.y,p.z])
    else if (grown(bot,p)) (p.x%spacing === 0 && p.z%spacing === 0 ? ripe : wild).push([p.x,p.y,p.z]) // Ours stand in rows.
    else if (p.x%spacing === 0 && p.z%spacing === 0 && room(bot,p) && visible(bot,p)) plots.push([p.x,p.y,p.z])
  }
  return {plots,growing,grown:ripe,wild,drops:fallen(bot,new Set(Object.entries(trees().saplings).flat()))}
}

// Where a tree was just cut its leaves are still there. They wither, and new trees grow through them.
const spot = (bot,p) => trees().soil.includes(read(bot,p.offset(0,-1,0))?.name) && [0,1].every(y => is('open',read(bot,p.offset(0,y,0))))

async function plant(bot, {sapling,target,again=false}, signal) {
  if (!Object.hasOwn(trees().saplings,sapling) || !Array.isArray(target) || target.length !== 3 || !target.every(Number.isSafeInteger)) throw Error('invalid-command')
  const p = new Vec3(...target), item = bot.inventory.items().find(i => i.name === sapling)
  if (bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' || !bot.entity.onGround || bot.currentWindow || !item ||
      bot.entity.position.floored().equals(p) || !(again === true ? spot(bot,p) : room(bot,p)) || p.offset(.5,0,.5).distanceTo(eye(bot)) > arm || !visible(bot,p)) throw Error('harvest-precondition')
  await bot.equip(item,'hand')
  signal.throwIfAborted()
  try { await bot.placeBlock(read(bot,p.offset(0,-1,0)),new Vec3(0,1,0)) } catch { /* Judged by the block below. */ }
  await settle(bot) // The server tells the new count later than the new block.
  return read(bot,p)?.name === sapling
}
module.exports = {grove, plant, room, grown, fell}
