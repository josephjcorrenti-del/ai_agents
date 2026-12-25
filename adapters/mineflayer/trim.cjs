'use strict'
// Clear natural leaves out of the next step of a path. Leaves placed by a player are never touched.
const {classify} = require('./terrain.cjs')
const {is} = require('./knowledge.cjs')
const {aim} = require('./station.cjs')
const wild = block => !!block && is('leaves',block) && String(block.getProperties?.()?.persistent) !== 'true'

// Blocks the body needs for one step, the same space that climbing and dropping check.
function space(start, end) {
  const top = Math.max(start.y,end.y)+1, cells = []
  for (const base of [start,end]) for (let y=base.y;y<=top;y++) cells.push(base.offset(0,y-base.y,0))
  return cells
}

async function trim(bot, {to}, signal) {
  const start = bot.entity.position.floored(), end = start.clone().set(...to), health = bot.health
  if (Math.abs(end.x-start.x)+Math.abs(end.z-start.z) !== 1 || Math.abs(end.y-start.y) > 1 || !bot.entity.onGround) throw Error('invalid-command')
  const blocked = space(start,end).filter(p => classify(bot.blockAt(p,false),'feet') === 'blocked')
  if (!blocked.every(p => wild(bot.blockAt(p,false)))) throw Error('unsafe-target')
  const leaves = [...new Set(blocked.map(p => bot.blockAt(p,false).name))]
  let cut = 0
  for (const p of blocked) {
    signal.throwIfAborted()
    const point = aim(bot,p)
    if (!point) throw Error('no-sight')
    await bot.lookAt(point,true)
    if (bot.health < health) throw Error('health-dropped')
    await bot.dig(bot.blockAt(p,false),'ignore')
    cut++
  }
  await bot.waitForTicks(2)
  return {cut,leaves}
}
module.exports = {trim, wild}
