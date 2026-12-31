'use strict'
// Put on armour he carries, where he wears none yet or where diamond is better. Return all he wears then.
const {settle} = require('./bag.cjs')
const places = {helmet:['head',5],chestplate:['torso',6],leggings:['legs',7],boots:['feet',8]}
async function wear(bot, signal) {
  for (const [kind,[place,slot]] of Object.entries(places)) {
    const item = bot.inventory.items().filter(i => i.name.endsWith('_'+kind)).sort((a,b) => (b.maxDurability ?? 0)-(a.maxDurability ?? 0))[0]
    const on = bot.inventory.slots[slot]
    // Only diamond and netherite take the place of what he wears. What is enchanted stays on.
    if (!item || on && (!/^(diamond|netherite)_/.test(item.name) || on.enchants?.length || (item.maxDurability ?? 0) <= (on.maxDurability ?? 0))) continue
    signal.throwIfAborted()
    try { await bot.equip(item,place) } catch { /* Judged by what he wears in the end. */ }
    await settle(bot)
  }
  return Object.values(places).map(([,slot]) => bot.inventory.slots[slot]?.name).filter(Boolean)
}
module.exports = {wear}
