'use strict'
// Cut wild plants, such as grass, for the seeds that sometimes fall from them. Where to stand is decided by the planner.
const {Vec3} = require('vec3')
const {gatherRule} = require('./knowledge.cjs')
const {visible, fallen, eye, arm} = require('./crops.cjs')
const reach = 16

function rule(item) {
  const known = gatherRule(item)
  if (known?.rule !== 'forage') throw Error('invalid-command')
  return known
}
const grows = (bot, plants, p) => {
  const block = bot.blockAt(p,false)
  return plants.includes(block?.name) && block.getProperties?.().half !== 'upper'
}

function wild(bot, item) {
  const {plants} = rule(item), here = bot.entity.position.floored(), found = []
  for (let x=-reach;x<=reach;x++) for (let z=-reach;z<=reach;z++) for (let y=-4;y<=4;y++) {
    const p = here.offset(x,y,z)
    if (grows(bot,plants,p) && visible(bot,p)) found.push(p)
  }
  return {plants:found.sort((a,b) => a.distanceTo(here)-b.distanceTo(here)).slice(0,128).map(p => [p.x,p.y,p.z]),drops:fallen(bot,new Set([item]))}
}

async function forage(bot, {item,targets}, signal, halted=() => false) {
  const {plants} = rule(item), health = bot.health
  if (!Array.isArray(targets) || !targets.length || targets.length > 32 ||
      !targets.every(p => Array.isArray(p) && p.length === 3 && p.every(Number.isSafeInteger))) throw Error('invalid-command')
  if (bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' || !bot.entity.onGround || bot.currentWindow) throw Error('harvest-precondition')
  let cut = 0
  for (const target of targets) {
    signal.throwIfAborted()
    if (bot.health < health) throw Error('health-dropped')
    if (halted()) break
    const p = new Vec3(...target), point = p.offset(.5,.3,.5)
    if (!grows(bot,plants,p) || point.distanceTo(eye(bot)) > arm || !visible(bot,p)) continue
    await bot.lookAt(point,true)
    await bot.dig(bot.blockAt(p,false),'ignore')
    if (!grows(bot,plants,p)) cut++
  }
  if (cut) await bot.waitForTicks(16) // What falls can be picked up after half a second.
  await bot._syncWindow?.(bot.inventory)
  signal.throwIfAborted()
  return {cut}
}
module.exports = {wild, forage}
