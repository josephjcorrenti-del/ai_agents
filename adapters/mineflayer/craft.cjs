'use strict'

function matches(bot, expected, inv = bot.inventory) {
  const counts = new Map()
  for (const {name,count} of inv.items()) counts.set(name,(counts.get(name) || 0)+count)
  return counts.size === Object.keys(expected).length &&
    [...counts].every(([name,n]) => expected[name] === n)
}

async function craft(bot, plan, signal) {
  signal.throwIfAborted()
  const {ingredient,used,product,made,before,after,minimumHealth} = plan
  const knowledge = require('../../src/minecraft_knowledge/data/java-1.21.1.json')
  const input = bot.registry.itemsByName[ingredient]?.id
  const output = bot.registry.itemsByName[product]?.id
  const plank = knowledge.plank_recipes[ingredient]
  const rule = Object.hasOwn(knowledge.recipes, product) ? knowledge.recipes[product] : null
  const pick = rule?.station === 'crafting_table'
  const wood = Object.values(knowledge.plank_recipes).some(([name]) => name === ingredient)
  const first = rule?.inputs[0]
  const valid = plank && plank[0] === product && used === 1 && made === plank[1] ||
    first && (first[0] === ingredient || first[0] === '$planks' && wood) &&
    used === first[1] && made === rule.made
  if (!input || !output) throw Error('invalid-command')
  if (plank && plank[0] !== product) throw Error('recipe-unavailable')
  if (!valid) throw Error('invalid-command')
  const stickCount = pick ? rule.inputs[1][1] : 0
  const stickId = pick ? bot.registry.itemsByName.stick.id : null
  if (bot.time?.isDay !== true) throw Error('daylight-required')
  if (bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' ||
      !bot.entity.onGround || bot.health < minimumHealth || bot.health <= 0 ||
      bot.currentWindow || bot.inventory.selectedItem || bot.inventory.emptySlotCount() < 1 ||
      !matches(bot,before)) throw Error('craft-blocked')
  const recipe = bot.recipesFor(output,null,made,pick).find(r =>
    r.requiresTable === pick && r.result.id === output && r.result.count === made &&
    r.delta.length === (pick ? 3 : 2) && r.delta.some(d => d.id === input && d.count === -used) &&
    (!pick || r.delta.some(d => d.id === stickId && d.count === -stickCount)) &&
    r.delta.some(d => d.id === output && d.count === made))
  if (!recipe) throw Error('recipe-unavailable')
  const health = bot.health
  let inv = bot.inventory
  if (typeof bot._syncWindow !== 'function' || inv.id !== 0) throw Error('craft-blocked')
  if (pick) {
    const {Vec3} = require('vec3')
    const pos = new Vec3(...plan.station)
    const block = bot.blockAt(pos,false)
    if (block?.name !== 'crafting_table') {
      throw Error('station-changed')
    }

    let confirmed = false
    search:
    for (const y of [.5,.1,.9]) {
      for (const x of [.5,.1,.9]) {
        for (const z of [.5,.1,.9]) {
          signal.throwIfAborted()
          const point = pos.offset(x,y,z)
          await bot.lookAt(point,true)

          signal.throwIfAborted()
          if (bot.blockAt(pos,false)?.name !== 'crafting_table') {
            throw Error('station-changed')
          }

          if (bot.blockAtCursor(4)?.position?.equals(pos)) {
            confirmed = true
            break search
          }
        }
      }
    }

    if (!confirmed) throw Error('station-changed')
    inv = await bot.openBlock(block)
    if (inv.type !== 'minecraft:crafting' || inv.inventoryStart !== 10) throw Error('wrong-window')
  }
  const width = pick ? 3 : 2
  const grid = Array(width*width).fill(null)
  if (!recipe.inShape) grid[0] = input
  else recipe.inShape.forEach((row,y) => row.forEach((cell,x) => {
    if (cell.id !== -1) grid[y*width+x] = cell.id
  }))
  if (grid.filter(id=>id===input).length !== used ||
      (pick && grid.filter(id=>id===stickId).length !== stickCount)) throw Error('recipe-unavailable')
  async function sync() {
    await bot._syncWindow(inv)
    signal.throwIfAborted()
    if (bot.health < health) throw Error('health-dropped')
    if ((bot.currentWindow || bot.inventory) !== inv || inv.selectedItem) throw Error('craft-unconfirmed')
  }
  await sync()
  if (!matches(bot,before,inv) || inv.slots.slice(0,grid.length+1).some(Boolean)) throw Error('craft-blocked')
  for (const id of new Set(grid.filter(Boolean))) {
    const slots = grid.flatMap((v,i) => v === id ? [i+1] : [])
    while (slots.length) {
      const source = inv.items().find(i => i.type === id)
      if (!source) throw Error('craft-input-mismatch')
      const slot = source.slot
      const amount = Math.min(source.count,slots.length)
      const excess = source.count > amount
      await bot.clickWindow(slot,0,0)
      for (let i=0;i<amount;i++) {
        signal.throwIfAborted()
        if (inv.selectedItem?.type !== id || bot.health < health) throw Error('craft-input-mismatch')
        await bot.clickWindow(slots.shift(),1,0)
      }
      if (excess) await bot.clickWindow(slot,0,0)
      await sync()
    }
  }
  for (const [i,id] of grid.entries()) {
    const part = inv.slots[i+1]
    if (id ? part?.type !== id || part.count !== 1 : !!part) throw Error('craft-input-mismatch')
  }
  const result = inv.slots[0]
  if (result?.type !== output || result.count !== made) throw Error('craft-output-mismatch')
  await bot.clickWindow(0,0,1)
  await sync()
  if (inv.slots.slice(0,grid.length+1).some(Boolean) || !matches(bot,after,inv)) throw Error('craft-unconfirmed')
  if (pick) {
    await bot.closeWindow(inv)
    await bot._syncWindow(bot.inventory)
    if (!matches(bot,after)) throw Error('craft-unconfirmed')
  }
}
module.exports = {craft, matches}
