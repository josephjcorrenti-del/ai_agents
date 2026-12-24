'use strict'
// Find containers, take food out of one, and eat. Which food is acceptable is decided by the planner.
const {Vec3} = require('vec3')
const {is, current} = require('./knowledge.cjs')
const {aim} = require('./station.cjs')
const reach = 16
const most = 16 // Never take more than this at once.
const edible = name => Object.hasOwn(current().foods,name)
const count = (bot,name) => bot.inventory.items().filter(i => i.name === name).reduce((n,i) => n+i.count,0)

// Containers in plain sight. One behind a wall or underground is not reported.
function containers(bot) {
  const here = bot.entity.position.floored(), found = []
  const eye = bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0)
  for (let x=-reach;x<=reach;x++) for (let z=-reach;z<=reach;z++) for (let y=-4;y<=4;y++) {
    const p = here.offset(x,y,z)
    if (!is('container',bot.blockAt(p,false))) continue
    const seen = [[.5,.8,.5],[.5,.5,.5],[.2,.5,.5],[.8,.5,.5],[.5,.5,.2],[.5,.5,.8]].some(at => {
      const way = p.offset(...at).minus(eye), far = way.norm()
      return bot.world?.raycast(eye,way.normalize(),far+1)?.position?.equals(p)
    })
    if (seen) found.push([p.x,p.y,p.z])
  }
  return found.slice(0,16)
}

async function take(bot, {position,wanted,limit}, signal) {
  if (!Array.isArray(wanted) || !wanted.length || !wanted.every(edible) ||
      !Number.isInteger(limit) || limit < 1 || limit > most) throw Error('invalid-command')
  const pos = new Vec3(...position), block = bot.blockAt(pos,false)
  if (!is('container',block)) throw Error('chest-changed')
  if (bot.currentWindow || bot.inventory.selectedItem || !bot.entity.onGround ||
      bot.inventory.emptySlotCount() < 2) throw Error('chest-blocked')
  // A full block on top keeps a chest shut.
  if (block.name === 'chest' && bot.blockAt(pos.offset(0,1,0),false)?.transparent === false) throw Error('chest-blocked')
  const point = aim(bot,pos)
  if (!point) throw Error('chest-blocked')
  await bot.lookAt(point,true)
  signal.throwIfAborted()
  let window
  try { window = await bot.openContainer(block) } catch { throw Error('chest-blocked') }
  const taken = {}
  let left = limit
  try {
    for (const name of wanted) {
      const id = bot.registry.itemsByName[name].id
      const held = window.containerItems().filter(i => i.type === id).reduce((n,i) => n+i.count,0)
      const amount = Math.min(held,left)
      if (!amount) continue
      signal.throwIfAborted()
      await window.withdraw(id,null,amount)
      taken[name] = amount
      left -= amount
    }
  } finally { await bot.closeWindow(window) }
  await bot._syncWindow(bot.inventory)
  signal.throwIfAborted()
  return taken
}

async function eat(bot, {item}, signal) {
  if (!edible(item)) throw Error('invalid-command')
  const stack = bot.inventory.items().find(i => i.name === item)
  if (!stack || bot.food >= 20 || bot.currentWindow || bot.inventory.selectedItem) throw Error('eat-blocked')
  const before = count(bot,item), hunger = bot.food
  await bot.equip(stack,'hand')
  signal.throwIfAborted()
  if (bot.heldItem?.name !== item) throw Error('eat-blocked')
  try { await bot.consume() } catch { throw Error('eat-blocked') }
  for (let tick=0;tick<40 && (bot.food <= hunger || count(bot,item) >= before);tick++) {
    await bot.waitForTicks(1)
    signal.throwIfAborted()
  }
  if (bot.food <= hunger || count(bot,item) !== before-1) throw Error('eat-blocked')
  return item
}
module.exports = {containers, take, eat}
