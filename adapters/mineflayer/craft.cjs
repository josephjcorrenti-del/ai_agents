'use strict'

function matches(bot, expected) {
  const counts = new Map()
  for (const {name,count} of bot.inventory.items()) counts.set(name,(counts.get(name) || 0)+count)
  return counts.size === Object.keys(expected).length &&
    [...counts].every(([name,n]) => expected[name] === n)
}

async function craft(bot, plan, signal) {
  signal.throwIfAborted()
  const {ingredient,used,product,made,before,after,minimumHealth} = plan
  const input = bot.registry.itemsByName[ingredient]?.id
  const output = bot.registry.itemsByName[product]?.id
  const table = product === 'crafting_table' && ingredient.endsWith('_planks') && used === 4 && made === 1
  const planks = product.endsWith('_planks') && /_(log|stem|block)$/.test(ingredient) &&
    used === 1 && [2,4].includes(made)
  if ((!table && !planks) || !input || !output) throw Error('invalid-command')
  if (bot.time?.isDay !== true) throw Error('daylight-required')
  if (bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' ||
      !bot.entity.onGround || bot.health < minimumHealth || bot.health <= 0 ||
      bot.currentWindow || bot.inventory.selectedItem || bot.inventory.emptySlotCount() < 1 ||
      !matches(bot,before)) throw Error('craft-blocked')
  const recipe = bot.recipesFor(output,null,made,null).find(r =>
    !r.requiresTable && r.result.id === output && r.result.count === made &&
    r.delta.length === 2 && r.delta.some(d => d.id === input && d.count === -used) &&
    r.delta.some(d => d.id === output && d.count === made))
  if (!recipe) throw Error('recipe-unavailable')
  const health = bot.health
  const inv = bot.inventory
  if (typeof bot._syncWindow !== 'function' || inv.id !== 0) throw Error('craft-blocked')
  async function sync() {
    await bot._syncWindow(inv)
    signal.throwIfAborted()
    if (bot.health < health) throw Error('health-dropped')
    if (bot.currentWindow || inv.selectedItem) throw Error('craft-unconfirmed')
  }
  await sync()
  if (!matches(bot,before) || inv.slots.slice(0,5).some(Boolean)) throw Error('craft-blocked')

  // Populate exactly one recipe in the player grid, returning excess to its slot.
  let placed = 0
  while (placed < used) {
    const source = inv.items().find(i => i.type === input)
    if (!source) throw Error('craft-input-mismatch')
    const slot = source.slot
    const amount = Math.min(source.count, used-placed)
    const excess = source.count > amount
    await bot.clickWindow(slot,0,0)
    for (let i=0; i<amount; i++) {
      signal.throwIfAborted()
      if (inv.selectedItem?.type !== input || bot.health < health) throw Error('craft-input-mismatch')
      await bot.clickWindow(++placed,1,0)
    }
    if (excess) await bot.clickWindow(slot,0,0)
    await sync()
  }
  for (let i=1; i<=4; i++) {
    const part = inv.slots[i]
    if (i <= used ? part?.type !== input || part.count !== 1 : !!part) throw Error('craft-input-mismatch')
  }
  // Never synthesize slot 0. Only take the result returned by the server.
  const result = inv.slots[0]
  if (result?.type !== output || result.count !== made) throw Error('craft-output-mismatch')
  await bot.clickWindow(0,0,1)
  await sync()
  if (inv.slots.slice(0,5).some(Boolean) || !matches(bot,after)) throw Error('craft-unconfirmed')
}
module.exports = {craft, matches}
