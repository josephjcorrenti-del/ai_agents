'use strict'

const {current} = require('./knowledge.cjs')

function matches(bot, expected, inv = bot.inventory) {
  const counts = new Map()
  for (const {name,count} of inv.items()) counts.set(name,(counts.get(name) || 0)+count)
  return counts.size === Object.keys(expected).length &&
    [...counts].every(([name,n]) => expected[name] === n)
}

// The server's own recipe for exactly the planned change of the inventory, or null.
function announced(bot, {ingredient,used,product,made,before,after}) {
  const names = [...new Set([...Object.keys(before),...Object.keys(after)])], change = name => (after[name] || 0)-(before[name] || 0)
  const spent = Object.fromEntries(names.filter(name => name !== product && change(name) < 0).map(name => [name,-change(name)]))
  if (change(product) !== made || spent[ingredient] !== used || names.some(name => name !== product && change(name) > 0)) return null
  const recipe = bot.cookbook?.find(product,made,spent)
  return recipe && {...recipe,parts:Object.entries(spent)}
}

// The same thing up to 16 times in a row. `before` and `after` are for all of them together.
async function craft(bot, plan, signal) {
  const {before,after,times=1} = plan
  if (!Number.isInteger(times) || times < 1 || times > 16) throw Error('invalid-command')
  if (times === 1) return await once(bot,plan,signal)
  const names = [...new Set([...Object.keys(before),...Object.keys(after)])]
  const step = Object.fromEntries(names.map(name => [name,((after[name] || 0)-(before[name] || 0))/times]))
  if (!Object.values(step).every(Number.isInteger)) throw Error('invalid-command')
  const held = n => Object.fromEntries(names.map(name => [name,(before[name] || 0)+n*step[name]]).filter(([,count]) => count))
  for (let n=0;n<times;n++) await once(bot,{...plan,before:held(n),after:held(n+1)},signal)
}

async function once(bot, plan, signal) {
  signal.throwIfAborted()
  const {ingredient,used,product,made,before,after,minimumHealth} = plan
  const {wood,recipes,packs} = current()
  const input = bot.registry.itemsByName[ingredient]?.id
  const output = bot.registry.itemsByName[product]?.id
  const plank = Object.hasOwn(wood,ingredient) && (wood[ingredient].product === product || !Object.hasOwn(recipes,product)) ? wood[ingredient] : null
  // A block gives back the nine it was made of.
  const rule = Object.hasOwn(packs ?? {},product) && packs[product] === ingredient ? {made:9,inputs:[{item:ingredient,count:1}]} :
    Object.hasOwn(recipes,product) ? recipes[product] : null
  const planks = Object.values(wood).map(r => r.product)
  // Some recipes take one thing or another, such as charcoal for coal. The change of the inventory tells which.
  const swapped = item => { const other = rule?.or?.[item]; return other && (before[other] || 0) > (after[other] || 0) ? other : item }
  // The exact inventory change names the wood used for any later plank input.
  const spent = planks.find(name => (before[name] || 0) > (after[name] || 0))
  const log = Object.keys(wood).find(name => (before[name] || 0) > (after[name] || 0))
  const parts = plank ? [[ingredient,1]] : (rule?.inputs ?? []).map(({item,count},i) =>
    [item === '$log' ? log : item !== '$planks' ? swapped(item) : i ? spent : planks.includes(ingredient) ? ingredient : null, count])
  if (!input || !output) throw Error('invalid-command')
  if (plank && plank.product !== product) throw Error('recipe-unavailable')
  const known = parts.length && parts[0][0] === ingredient && used === parts[0][1] && made === (plank ?? rule).made &&
    parts.every(([name]) => bot.registry.itemsByName[name])
  // Not in shared knowledge, or not like this: then the server must have announced it.
  const taught = known ? null : announced(bot,plan)
  if (!known && !taught) throw Error('invalid-command')
  if (taught) parts.splice(0,parts.length,...taught.parts)
  const station = taught ? taught.table ? 'crafting_table' : undefined : rule?.station
  if (station && station !== 'crafting_table') throw Error('recipe-unavailable')
  const needs = new Map()
  for (const [name,n] of parts) {
    const id = bot.registry.itemsByName[name].id
    needs.set(id,(needs.get(id) || 0)+n)
  }
  if (bot.time?.isDay !== true && !(plan.below === true && require('./mine.cjs').below(bot))) throw Error('daylight-required')
  if (bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' ||
      !bot.entity.onGround || bot.health < minimumHealth || bot.health <= 0 ||
      bot.currentWindow || bot.inventory.selectedItem || bot.inventory.emptySlotCount() < 1 ||
      !matches(bot,before)) throw Error('craft-blocked')
  const recipe = taught ? {} : bot.recipesFor(output,null,made,!!station).find(r =>
    r.requiresTable === !!station && r.result.id === output && r.result.count === made &&
    r.delta.length === needs.size+1 && [...needs].every(([id,n]) => r.delta.some(d => d.id === id && d.count === -n)) &&
    r.delta.some(d => d.id === output && d.count === made))
  if (!recipe) throw Error('recipe-unavailable')
  const health = bot.health
  let inv = bot.inventory
  if (typeof bot._syncWindow !== 'function' || inv.id !== 0) throw Error('craft-blocked')
  if (station) {
    const {Vec3} = require('vec3')
    const pos = new Vec3(...plan.station)
    const block = bot.blockAt(pos,false)
    if (block?.name !== station) {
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
          if (bot.blockAt(pos,false)?.name !== station) {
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
  const width = station ? 3 : 2
  const grid = Array(width*width).fill(null)
  if (taught) taught.grid(width).forEach((name,i) => { if (name) grid[i] = bot.registry.itemsByName[name].id })
  else if (!recipe.inShape) {
    const loose = [...needs].flatMap(([id,n]) => Array(n).fill(id))
    if (loose.length > grid.length) throw Error('recipe-unavailable')
    loose.forEach((id,i) => { grid[i] = id })
  }
  else recipe.inShape.forEach((row,y) => row.forEach((cell,x) => {
    if (cell.id !== -1) grid[y*width+x] = cell.id
  }))
  if ([...needs].some(([id,n]) => grid.filter(v => v === id).length !== n) ||
      grid.filter(Boolean).length !== [...needs.values()].reduce((a,b) => a+b,0)) throw Error('recipe-unavailable')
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
  if (station) {
    await bot.closeWindow(inv)
    await bot._syncWindow(bot.inventory)
    if (!matches(bot,after)) throw Error('craft-unconfirmed')
  }
}
module.exports = {craft, matches}
