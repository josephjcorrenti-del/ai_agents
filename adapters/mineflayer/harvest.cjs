'use strict'
const mining = require('./mining.cjs')
const {treeLog,overhead,remnant,dry:dryLeaves} = require('./wood.cjs')
const {is,gatherRule} = require('./knowledge.cjs')
const {matches} = require('./craft.cjs')
const {classify} = require('./terrain.cjs')
const {safeGround} = require('./ground.cjs')
const {elevation} = require('./elevation.cjs')
const {Vec3} = require('vec3')

function count(bot, name = 'red_sand') {
  return bot.inventory.items().filter(item => item.name === name)
    .reduce((total, item) => total + item.count, 0)
}

function validate(bot, plan) {
  if (plan.expectedStock && !matches(bot,plan.expectedStock)) throw Error('harvest-precondition')
  const rule = gatherRule(plan.item ?? 'red_sand') // Version 1 requests may omit the item.
  if (!rule) throw Error('invalid-command')
  const mine = rule.rule === 'mine'
  const ground = plan.ground === true
  const side = mine && plan.side === true && !ground
  if (ground && !mine && (!plan.item || rule.rule !== 'raised' || !plan.daylightOnly)) throw Error('invalid-command')
  const trunk = treeLog(plan.item)
  if ((trunk || plan.daylightOnly) && bot.time?.isDay !== true) throw Error('daylight-required')
  const upper = trunk && plan.upper === true
  const target = new Vec3(...plan.target)
  const base = bot.entity.position.floored()
  const stump = trunk && plan.remnant === true
  if (stump && (upper || plan.overhead || !plan.daylightOnly || !plan.expectedStock)) throw Error('invalid-command')
  const high = trunk && plan.overhead === true
  const distance = Math.abs(target.x-base.x) + Math.abs(target.z-base.z)
  if (plan.target.length !== 3 || !plan.target.every(Number.isSafeInteger) ||
      bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' ||
      !bot.entity.onGround || bot.entity.position.y !== (high || side ? base.y : target.y - Number(trunk && !stump) - Number(upper) + Number(ground)) ||
      distance !== (high ? 0 : 1) ||
      base.x !== plan.approach[0] || base.z !== plan.approach[1] ||
      (ground ? !safeGround(bot, target, false, bot.entity.position, mine ? rule.source : null) : bot.entity.position.distanceTo(base.offset(.5,0,.5)) > .25) ||
      bot.health < plan.minimumHealth || (!mine && bot.heldItem) || count(bot, plan.item) !== plan.before ||
      bot.inventory.emptySlotCount() < 1) throw Error('harvest-precondition')
  const read = pos => bot.blockAt(pos, false)
  const block = read(target)
  if (block?.name !== (mine ? rule.source : plan.item ?? 'red_sand') || !bot.canDigBlock(block) ||
      classify(read(base.offset(0,-1,0)), 'floor') !== 'clear') throw Error('unsafe-target')
  if (mine) {
    mining.checkTool(bot,plan,block)
    if (!ground && !(side ? mining.sideCut(bot,target,rule.source) : mining.exposed(bot,target,rule.source))) throw Error('unsafe-target')
    return block
  }
  if (stump) {
    if (!remnant(bot,target,plan.item)) throw Error('unsafe-target')
    return block
  }
  if (high) {
    if (!overhead(bot,target,plan.item)) throw Error('unsafe-target')
    return block
  }
  if (ground) return block
  const below = read(target.offset(0,-1,0))
  const above = read(target.offset(0,1,0))
  if (trunk) {
    const vertical = b => b?.name === plan.item && b.getProperties?.().axis === 'y'
    if (upper) {
      if (!vertical(read(target.offset(0,-2,0))) || below?.name !== 'air' || !vertical(block) ||
          !(vertical(above) || dryLeaves(above))) throw Error('unsafe-target')
    } else if (![below, block, above].every(vertical)) throw Error('unsafe-target')
  } else if (classify(below, 'floor') !== 'clear' || above?.name !== 'air') {
    throw Error('unsafe-target')
  }
  for (const [x,z] of [[1,0],[-1,0],[0,1],[0,-1]]) {
    const side = read(target.offset(x,0,z))
    if (trunk) {
      if (classify(side, 'feet') !== 'clear' && !(upper && dryLeaves(side))) throw Error('unsafe-neighbor')
      continue
    }
    if (!is('loose_neighbor',side)) throw Error('unsafe-neighbor')
  }
  return block
}

// Ignore older drops and wait for item metadata before committing to movement.
function newDrop(bot, prior, target, name) {
  return Object.values(bot.entities ?? {}).some(entity => {
    if (prior.has(entity.id) || !entity.position?.floored().equals(target)) return false
    try {
      const stack = entity.getDroppedItem?.()
      return stack?.name === name && stack.count === 1
    } catch { return false }
  })
}

// Dropped items worth fetching. The planner decides whether a safe route reaches one.
function dropsNearby(bot) {
  const here = bot.entity.position, found = []
  for (const entity of Object.values(bot.entities ?? {})) {
    let stack
    try { stack = entity.getDroppedItem?.() } catch { continue }
    const p = entity.position
    if (!p || !(gatherRule(stack?.name) || stack?.name === 'crafting_table') || Math.max(Math.abs(p.x-here.x),Math.abs(p.z-here.z)) > 5 || Math.abs(p.y-here.y) > 3) continue
    found.push({name:stack.name,position:[p.x,p.y,p.z].map(v => Math.round(v*100)/100)})
  }
  return found.slice(0,16)
}

// Press against the standing trunk to extend pickup reach, then step back.
// Its lowest log stops the player, so this cannot leave the current block.
async function lean(bot, target, signal) {
  const base = bot.entity.position.floored(), center = base.offset(.5,0,.5)
  const foot = new Vec3(target.x,base.y,target.z)
  if (bot.blockAt(foot,false)?.boundingBox !== 'block') return
  const eye = bot.entity.eyeHeight || 1.62
  await bot.lookAt(foot.offset(.5,eye,.5),true)
  const along = () => (bot.entity.position.x-center.x)*(target.x-base.x) + (bot.entity.position.z-center.z)*(target.z-base.z)
  const step = async (control,done) => {
    bot.setControlState(control,true)
    try {
      for (let tick = 0; tick < 12 && !done(); tick++) {
        await bot.waitForTicks(1)
        signal.throwIfAborted()
      }
    } finally { bot.clearControlStates() }
    await bot.waitForTicks(6)
    signal.throwIfAborted()
  }
  await step('forward',() => along() >= .19)
  await step('back',() => along() <= .12) // Leave room to walk away from the trunk.
  if (!bot.entity.onGround || bot.entity.position.distanceTo(center) > .25) throw Error('harvest-interrupted')
}

async function collectBelow(bot, start, target, signal) {
  const base = start.floored()
  const direction = target.x > base.x ? 'east' : target.x < base.x ? 'west'
    : target.z > base.z ? 'south' : 'north'
  const back = {east:'west',west:'east',north:'south',south:'north'}
  const health = bot.health
  if (bot.time?.isDay !== true ||
      !safeGround(bot,target,true)) throw Error('unsafe-ledge')
  await elevation(bot,'down',direction,signal,true)
  // Return even if the drop disappeared. Never mine a second block.
  await bot.waitForTicks(8)
  signal.throwIfAborted()
  if (bot.health < health || !bot.entity.position.floored().equals(target)) throw Error('harvest-interrupted')
  await elevation(bot,'up',back[direction],signal,true)
  if (!safeGround(bot,target,true) || !bot.entity.position.floored().equals(base)) throw Error('harvest-interrupted')
}

// Select an empty hotbar slot without dropping or moving inventory.
async function freeHand(bot, signal) {
  if (!bot.heldItem) return true
  const slot = bot.inventory.slots.slice(bot.QUICK_BAR_START, bot.QUICK_BAR_START + 9)
    .findIndex(item => item == null)
  if (slot < 0) return false
  bot.setQuickBarSlot(slot)
  await bot.waitForTicks(1)
  signal.throwIfAborted()
  return true
}

async function harvest(bot, plan, signal) {
  signal.throwIfAborted()
  const mine = gatherRule(plan.item)?.rule === 'mine'
  if (mine) {
    if (bot.time?.isDay !== true) throw Error('daylight-required')
    await mining.equip(bot,plan,signal)
  } else if (plan.daylightOnly && !await freeHand(bot,signal)) throw Error('harvest-precondition')
  const block = validate(bot, plan)
  const start = bot.entity.position.clone()
  const health = bot.health
  let interrupted = false
  let leaning = false
  function stop() {
    interrupted = true
    if (bot.targetDigBlock) bot.stopDigging()
  }
  function monitor() {
    if (bot.health < health || !bot.entity.onGround || (!leaning && start.distanceTo(bot.entity.position) > .05)) stop()
  }
  signal.addEventListener('abort', stop, {once:true})
  bot.on('health', monitor)
  bot.on('physicsTick', monitor)
  bot.on('forcedMove', stop)
  try {
    // Under a low canopy the center ray can clip leaves above the player.
    // Try low points through the gap without moving or starting a dig.
    const upper = treeLog(plan.item) && plan.upper === true
    const heights = plan.overhead ? [.05] : upper ? [.01, .08, .5] : [plan.ground ? .99 : .5]
    const points = plan.side && mine
      ? [mining.sideAim(bot,block.position).point].filter(Boolean)
      : heights.map(height=>block.position.offset(plan.overhead || plan.remnant ? .51 : .5,height,.5))
    let current
    for (const point of points) {
      await bot.lookAt(point, true)
      signal.throwIfAborted()
      monitor()
      if (interrupted) throw Error('harvest-interrupted')
      const candidate = validate(bot, plan)
      if (!bot.blockAtCursor(4)?.position.equals(candidate.position)) continue
      if (upper && bot.world?.raycast) {
        // Mineflayer's cursor starts at entity.height, lookAt uses eyeHeight.
        const {position,eyeHeight,yaw,pitch} = bot.entity
        const eye = position.offset(0,eyeHeight,0)
        const dir = new Vec3(-Math.sin(yaw)*Math.cos(pitch), Math.sin(pitch),
          -Math.cos(yaw)*Math.cos(pitch))
        if (!bot.world.raycast(eye,dir,4)?.position.equals(candidate.position)) continue
      }
      current = candidate
      break
    }
    if (!current) throw Error('no-sight')
    // One attempt only. A local air update alone cannot confirm collection.
    const prior = new Set(Object.values(bot.entities ?? {}).map(e => e.id))
    await bot.dig(current, 'ignore')
    for (let tick = 0; tick < 60; tick++) {
      await bot.waitForTicks(1)
      if (interrupted) throw Error('harvest-interrupted')
      if (bot.blockAt(current.position, false)?.name !== 'air') throw Error('block-not-removed')
      if (plan.ground && !safeGround(bot, current.position, true)) throw Error('harvest-interrupted')
      const amount = count(bot, plan.item)
      if (amount === plan.before + 1) return 'direct'
      if (amount !== plan.before) throw Error('pickup-unconfirmed')
      if (tick === 19 && treeLog(plan.item) && !plan.overhead && !plan.remnant) {
        leaning = true
        await lean(bot,current.position,signal)
      }
      if (plan.ground && tick >= 19 && newDrop(bot,prior,current.position,plan.item)) {
        bot.off('physicsTick', monitor)
        bot.off('health', monitor)
        await collectBelow(bot,start,current.position,signal)
        if (interrupted || bot.health < health) throw Error('harvest-interrupted')
        if (count(bot, plan.item) === plan.before + 1) return 'recovered'
        break
      }
    }
    throw Error('pickup-unconfirmed')
  } finally {
    signal.removeEventListener('abort', stop)
    bot.off('health', monitor)
    bot.off('physicsTick', monitor)
    bot.off('forcedMove', stop)
  }
}
module.exports = {harvest, dropsNearby, freeHand}
