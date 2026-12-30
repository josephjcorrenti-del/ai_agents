'use strict'
// Put on armour he carries, where he wears none yet. Return all he wears then.
const {settle} = require('./bag.cjs')
const places = {helmet:['head',5],chestplate:['torso',6],leggings:['legs',7],boots:['feet',8]}
async function wear(bot, signal) {
  for (const [kind,[place,slot]] of Object.entries(places)) {
    const item = bot.inventory.items().filter(i => i.name.endsWith('_'+kind)).sort((a,b) => (b.maxDurability ?? 0)-(a.maxDurability ?? 0))[0]
    if (!item || bot.inventory.slots[slot]) continue
    signal.throwIfAborted()
    try { await bot.equip(item,place) } catch { /* Judged by what he wears in the end. */ }
    await settle(bot)
  }
  return Object.values(places).map(([,slot]) => bot.inventory.slots[slot]?.name).filter(Boolean)
}
module.exports = {wear}
