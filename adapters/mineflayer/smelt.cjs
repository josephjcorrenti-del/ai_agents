'use strict'
// Smelt a few items in a furnace nearby and wait for them. A furnace that burns or holds someone's items is left alone.
// Unused fuel in a cold one is taken out for the time being and put back afterwards.
const {Vec3} = require('vec3')
const {current} = require('./knowledge.cjs')
const {aim} = require('./station.cjs')
const count = (bot,name) => bot.inventory.items().filter(i => i.name === name).reduce((n,i) => n+i.count,0)

const cooling = 320 // Ticks a plank burns at most, and a little more.

async function smelt(bot, {position,product,fuel,quantity}, signal, halted=() => false) {
  const rule = Object.hasOwn(current().recipes,product) ? current().recipes[product] : null
  if (!rule?.smelt || !Number.isInteger(quantity) || quantity < 1 || quantity > 8 || !Object.values(current().wood).some(w => w.product === fuel)) throw Error('invalid-command')
  const input = rule.inputs[0].item, pos = new Vec3(...position), block = bot.blockAt(pos,false)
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
module.exports = {smelt}
