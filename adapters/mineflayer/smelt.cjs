'use strict'
// Smelt a few items in a furnace nearby and wait for them. A furnace that burns or holds someone's items is left alone.
// Unused fuel in a cold one is taken out for the time being and put back afterwards.
const {Vec3} = require('vec3')
const {current} = require('./knowledge.cjs')
const {aim} = require('./station.cjs')
const count = (bot,name) => bot.inventory.items().filter(i => i.name === name).reduce((n,i) => n+i.count,0)

// A recipe for "$log" takes any wood.
const takes = (rule,input) => rule.inputs[0].item === input || rule.inputs[0].item === '$log' && Object.hasOwn(current().wood,input)
const cooling = 320 // Ticks a plank burns at most, and a little more.

async function smelt(bot, {position,product,input,fuel,quantity}, signal, halted=() => false) {
  const rule = Object.hasOwn(current().recipes,product) ? current().recipes[product] : null
  if (!rule?.smelt || !Number.isInteger(quantity) || quantity < 1 || quantity > 8 || !Object.values(current().wood).some(w => w.product === fuel)) throw Error('invalid-command')
  if (!takes(rule,input)) throw Error('invalid-command')
  const pos = new Vec3(...position), block = bot.blockAt(pos,false)
  if (block?.name !== rule.station) throw Error('chest-changed')
  if (count(bot,input) < quantity || count(bot,fuel) < quantity || bot.currentWindow || bot.inventory.emptySlotCount() < 2) throw Error('chest-blocked')
  const point = aim(bot,pos)
  if (!point) throw Error('chest-blocked')
  await bot.lookAt(point,true)
  signal.throwIfAborted()
  let furnace
  try { furnace = await bot.openFurnace(block) } catch { throw Error('chest-blocked') }
  const lit = () => String(bot.blockAt(pos,false)?.getProperties?.().lit) === 'true'
  let spare = null, own = false
  try {
    if (furnace.inputItem() || furnace.outputItem()) throw Error('furnace-busy')
    // It stays lit for a while after his own smelting. With fuel in it, wait until it is really cold.
    for (let tick=0;furnace.fuelItem() && lit();tick++) {
      signal.throwIfAborted()
      if (tick >= cooling || halted() || furnace.inputItem() || furnace.outputItem()) throw Error('furnace-busy')
      await bot.waitForTicks(1)
    }
    if (furnace.fuelItem()) {
      const {type,count} = furnace.fuelItem()
      await furnace.takeFuel()
      spare = {type,count}
    }
    const id = name => bot.registry.itemsByName[name].id
    own = true
    await furnace.putFuel(id(fuel),null,quantity)
    await furnace.putInput(id(input),null,quantity)
    // Ten seconds for each item. A plank burns for one and a half of them.
    for (let tick=0;tick<quantity*200+100 && (furnace.outputItem()?.count ?? 0) < quantity;tick++) {
      if (signal.aborted || halted()) break
      await bot.waitForTicks(1)
    }
  } finally {
    // Whatever happened: his things out, then the fuel that was there back in.
    try {
      if (own) {
        if (furnace.outputItem()) await furnace.takeOutput()
        if (furnace.inputItem()) await furnace.takeInput()
        if (furnace.fuelItem()) await furnace.takeFuel()
      }
      if (spare) await furnace.putFuel(spare.type,null,spare.count)
    } finally { await bot.closeWindow(furnace) }
  }
  await bot._syncWindow(bot.inventory)
  signal.throwIfAborted()
}

// How many things one piece of this fuel smelts. Unknown for what is no fuel.
const burns = fuel => Object.hasOwn(current().fuels,fuel) ? current().fuels[fuel] : Object.values(current().wood).some(w => w.product === fuel) ? current().fuels.$planks : undefined

// Take out of his own furnace what is done, fill it up, and leave it burning while he has other work.
// At home others use the furnaces too. There `ours` tells what he expects to find in it, or null when he left nothing there. Anything else stays where it is.
async function stoke(bot, {position,input,fuel,quantity,ours}, signal) {
  const rule = Object.values(current().recipes).find(r => r.smelt && takes(r,input)), each = burns(fuel)
  if (quantity && (!rule || !each) || !Number.isInteger(quantity) || quantity < 0 || quantity > 64) throw Error('invalid-command')
  const pos = new Vec3(...position), block = bot.blockAt(pos,false), coal = quantity ? Math.ceil(quantity/each) : 0
  if (block?.name !== (rule?.station ?? 'furnace')) throw Error('chest-changed')
  if (bot.currentWindow || bot.inventory.emptySlotCount() < 1 || quantity && (count(bot,input) < quantity || count(bot,fuel) < coal)) throw Error('chest-blocked')
  const point = aim(bot,pos)
  if (!point) throw Error('chest-blocked')
  await bot.lookAt(point,true)
  signal.throwIfAborted()
  let furnace
  try { furnace = await bot.openFurnace(block) } catch { throw Error('chest-blocked') }
  const got = {}, id = name => bot.registry.itemsByName[name].id
  const becomes = item => Object.entries(current().recipes).find(([,r]) => r.smelt && takes(r,item.name))?.[0]
  let loaded = 0, left = 0, taken = false
  try {
    const done = furnace.outputItem(), rest = furnace.inputItem(), other = furnace.fuelItem() && quantity && furnace.fuelItem().type !== id(fuel)
    if (ours !== undefined) taken = Boolean(done && done.name !== ours || rest && becomes(rest) !== ours || other && !ours)
    left = rest?.count ?? 0
    if (done && !taken) { await furnace.takeOutput(); got[done.name] = done.count }
    // What is still in there is smelted first.
    if (quantity && !taken && !furnace.inputItem() && (!furnace.fuelItem() || furnace.fuelItem().type === id(fuel))) {
      await furnace.putFuel(id(fuel),null,coal)
      await furnace.putInput(id(input),null,quantity)
      loaded = quantity
    }
  } finally { await bot.closeWindow(furnace) }
  await bot._syncWindow(bot.inventory)
  signal.throwIfAborted()
  return {got,loaded,left,taken}
}
module.exports = {smelt, stoke}
