'use strict'
// Put on armour he carries, where he wears none yet or where diamond is better. Return all he wears then.
const {settle} = require('./bag.cjs')
const places = {helmet:['head',5],chestplate:['torso',6],leggings:['legs',7],boots:['feet',8]}
// With `gold` one golden piece goes on, which piglins respect, whatever he wears there. Otherwise anything better takes its place again.
async function wear(bot, signal, gold=false) {
  const golden = n => /^golden_/.test(n ?? '')
  let shown = Object.values(places).some(([,slot]) => golden(bot.inventory.slots[slot]?.name))
  for (const [kind,[place,slot]] of Object.entries(places)) {
    const item = bot.inventory.items().filter(i => i.name.endsWith('_'+kind)).sort((a,b) => (b.maxDurability ?? 0)-(a.maxDurability ?? 0))[0]
    const on = bot.inventory.slots[slot], token = gold && !shown && bot.inventory.items().find(i => golden(i.name) && i.name.endsWith('_'+kind))
    if (token) {
      signal.throwIfAborted()
      try { await bot.equip(token,place) } catch { /* Judged by what he wears in the end. */ }
      await settle(bot)
      shown = golden(bot.inventory.slots[slot]?.name)
      continue
    }
    if (gold && golden(on?.name)) continue
    // Only diamond and netherite take the place of what he wears. What is enchanted stays on.
    if (!item || on && (!/^(diamond|netherite)_/.test(item.name) && !golden(on.name) || on.enchants?.length || (item.maxDurability ?? 0) <= (on.maxDurability ?? 0))) continue
    signal.throwIfAborted()
    try { await bot.equip(item,place) } catch { /* Judged by what he wears in the end. */ }
    await settle(bot)
  }
  return Object.values(places).map(([,slot]) => bot.inventory.slots[slot]?.name).filter(Boolean)
}
module.exports = {wear}
