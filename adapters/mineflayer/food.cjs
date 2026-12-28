'use strict'
// Find containers, take food out of one, and eat. Which food is acceptable is decided by the planner.
const {Vec3} = require('vec3')
const {is, current} = require('./knowledge.cjs')
const {aim} = require('./station.cjs')
const reach = 16
const most = 16 // Never take more than this at once.
const load = 27*64 // The most one visit to a chest moves.
const edible = name => Object.hasOwn(current().foods,name)
const count = (bot,name,window) => (window?.items?.() ?? bot.inventory.items()).filter(i => i.name === name).reduce((n,i) => n+i.count,0)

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
  return found.slice(0,64)
}

// Both halves of a double chest hold the same things.
function contents(block, window) {
  const {type,facing} = block.getProperties?.() ?? {}, p = block.position, items = {}
  const round = ['north','east','south','west'], ways = [[0,-1],[1,0],[0,1],[-1,0]]
  const [x,z] = type === 'left' ? ways[(round.indexOf(facing)+1)%4] : type === 'right' ? ways[(round.indexOf(facing)+3)%4] : [0,0]
  const held = window.containerItems?.() ?? []
  for (const {name,count} of held) items[name] = (items[name] ?? 0)+count
  // Tools and the like take a slot each, so only the window itself tells how many are free.
  const free = Number.isInteger(window.inventoryStart) ? {free:window.inventoryStart-held.length} : {}
  return {blocks:[[p.x,p.y,p.z],...(x || z ? [[p.x+x,p.y,p.z+z]] : [])],items,...free}
}

// Open a container in reach, use it, and always close it again.
async function opened(bot, position, signal, use, left={}) {
  const pos = new Vec3(...position), block = bot.blockAt(pos,false)
  if (!is('container',block)) throw Error('chest-changed')
  // Looking and putting away need no free slot. With a full bag it is the only way to empty it.
  if (bot.currentWindow || bot.inventory.selectedItem || !bot.entity.onGround) throw Error('chest-blocked')
  // A full block on top keeps a chest shut.
  if (block.name === 'chest' && bot.blockAt(pos.offset(0,1,0),false)?.transparent === false) throw Error('chest-blocked')
  const point = aim(bot,pos)
  if (!point) throw Error('chest-blocked')
  await bot.lookAt(point,true)
  signal.throwIfAborted()
  let window
  try { window = await bot.openContainer(block) } catch { throw Error('chest-blocked') }
  try {
    await use(window)
    left.contents = contents(block,window)
  } finally { await bot.closeWindow(window) }
  await bot._syncWindow(bot.inventory)
  signal.throwIfAborted()
}

async function take(bot, {position,wanted,limit}, signal, report) {
  if (!Array.isArray(wanted) || !wanted.length || !wanted.every(edible) ||
      !Number.isInteger(limit) || limit < 1 || limit > most) throw Error('invalid-command')
  if (bot.inventory.emptySlotCount() < 2) throw Error('chest-blocked')
  const taken = {}
  let left = limit
  await opened(bot,position,signal,async window => {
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
  },report)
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
// Put exact amounts into a container. The rest stays when it is full.
async function store(bot, {position,items}, signal, report) {
  const wanted = Object.entries(items ?? {})
  if (!wanted.length || !wanted.every(([name,n]) => Object.hasOwn(bot.registry.itemsByName,name) && Number.isInteger(n) && n > 0) ||
      wanted.reduce((sum,[,n]) => sum+n,0) > load) throw Error('invalid-command')
  const stored = {}
  await opened(bot,position,signal,async window => {
    for (const [name,n] of wanted) {
      const before = count(bot,name,window)
      if (before < n) throw Error('chest-blocked')
      signal.throwIfAborted()
      try { await window.deposit(bot.registry.itemsByName[name].id,null,n) } catch { /* Full. Counted below. */ }
      const moved = before-count(bot,name,window)
      if (moved) stored[name] = moved
    }
  },report)
  return stored
}
// Take exact amounts of named items, or as much of each as there is. Of tools the most worn go first, enchanted ones last.
// `uses` says for how many blocks a tool is needed: he takes no more of them than that takes, and no enchanted one.
async function withdraw(bot, {position,items,uses={}}, signal, report={}) {
  const wanted = Object.entries(items ?? {})
  if (!wanted.length || !wanted.every(([name,n]) => Object.hasOwn(bot.registry.itemsByName,name) && Number.isInteger(n) && n > 0) ||
      wanted.reduce((sum,[,n]) => sum+n,0) > load || !Object.values(uses).every(n => Number.isInteger(n) && n > 0)) throw Error('invalid-command')
  if (bot.inventory.emptySlotCount() <= wanted.length) throw Error('chest-blocked')
  const withdrawn = {}
  await opened(bot,position,signal,async window => {
    for (const [name,n] of wanted) {
      const {id} = bot.registry.itemsByName[name]
      const amount = Math.min(n,window.containerItems().filter(i => i.type === id).reduce((sum,i) => sum+i.count,0))
      if (!amount) continue
      signal.throwIfAborted()
      if (bot.registry.itemsByName[name].maxDurability) {
        const left = i => i.maxDurability-(i.durabilityUsed ?? 0), magic = i => i.enchants?.length ? 1 : 0
        const tools = window.containerItems().filter(i => i.type === id && !(uses[name] && magic(i))).sort((a,b) => magic(a)-magic(b) || left(a)-left(b))
        let got = 0
        for (const tool of tools.slice(0,amount)) {
          // One place in the bag stays free, for what he digs.
          if (uses[name] && got >= uses[name] || bot.inventory.emptySlotCount() < 2) break
          signal.throwIfAborted()
          await bot.transfer({window,itemType:id,metadata:null,count:1,sourceStart:tool.slot,sourceEnd:tool.slot+1,destStart:window.inventoryStart,destEnd:window.inventoryEnd})
          got += left(tool)
          withdrawn[name] = (withdrawn[name] ?? 0)+1
        }
        if (uses[name]) report.uses = {...report.uses,[name]:got}
        continue
      }
      await window.withdraw(id,null,amount)
      withdrawn[name] = amount
    }
  },report)
  return withdrawn
}
async function look(bot, {position}, signal, report) { await opened(bot,position,signal,async () => {},report) }
module.exports = {containers, take, eat, store, withdraw, look}
