'use strict'
const {classify} = require('./terrain.cjs')
const {Vec3} = require('vec3')

function count(bot, name = 'red_sand') {
  return bot.inventory.items().filter(item => item.name === name)
    .reduce((total, item) => total + item.count, 0)
}

function validate(bot, plan) {
  const oak = plan.item === 'oak_log'
  if (plan.item && !oak && plan.item !== 'red_sand') throw Error('invalid-command')
  if (oak && bot.time?.isDay !== true) throw Error('daylight-required')
  const target = new Vec3(...plan.target)
  const base = bot.entity.position.floored()
  const distance = Math.abs(target.x-base.x) + Math.abs(target.z-base.z)
  if (plan.target.length !== 3 || !plan.target.every(Number.isSafeInteger) ||
      bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' ||
      !bot.entity.onGround || bot.entity.position.y !== target.y - Number(oak) || distance !== 1 ||
      base.x !== plan.approach[0] || base.z !== plan.approach[1] ||
      bot.entity.position.distanceTo(base.offset(.5,0,.5)) > .25 ||
      bot.health < plan.minimumHealth || bot.heldItem || count(bot, plan.item) !== plan.before ||
      bot.inventory.emptySlotCount() < 1) throw Error('harvest-precondition')
  const read = pos => bot.blockAt(pos, false)
  const block = read(target)
  if (block?.name !== (plan.item ?? 'red_sand') || !bot.canDigBlock(block) ||
      classify(read(base.offset(0,-1,0)), 'floor') !== 'clear') throw Error('unsafe-target')
  const below = read(target.offset(0,-1,0))
  const above = read(target.offset(0,1,0))
  if (oak) {
    if ([below, block, above].some(b => b?.name !== 'oak_log' || b.getProperties().axis !== 'y')) {
      throw Error('unsafe-target')
    }
  } else if (classify(below, 'floor') !== 'clear' || above?.name !== 'air') {
    throw Error('unsafe-target')
  }
  for (const [x,z] of [[1,0],[-1,0],[0,1],[0,-1]]) {
    const side = read(target.offset(x,0,z))
    if (oak) {
      if (classify(side, 'feet') !== 'clear') throw Error('unsafe-neighbor')
      continue
    }
    if (!['air','dead_bush','red_sand','sand','terracotta'].includes(side?.name) &&
        !side?.name?.endsWith('_terracotta')) throw Error('unsafe-neighbor')
  }
  return block
}

async function harvest(bot, plan, signal) {
  signal.throwIfAborted()
  const block = validate(bot, plan)
  const start = bot.entity.position.clone()
  const health = bot.health
  let interrupted = false
  function stop() {
    interrupted = true
    if (bot.targetDigBlock) bot.stopDigging()
  }
  function monitor() {
    if (bot.health < health || !bot.entity.onGround || start.distanceTo(bot.entity.position) > .05) stop()
  }
  signal.addEventListener('abort', stop, {once:true})
  bot.on('health', monitor)
  bot.on('physicsTick', monitor)
  bot.on('forcedMove', stop)
  try {
    await bot.lookAt(block.position.offset(.5,.5,.5), true)
    monitor()
    if (interrupted) throw Error('harvest-interrupted')
    const current = validate(bot, plan)
    if (!bot.blockAtCursor(4)?.position.equals(current.position)) throw Error('no-sight')
    // One attempt only. A local air update alone cannot confirm collection.
    await bot.dig(current, 'ignore')
    for (let tick = 0; tick < 60; tick++) {
      await bot.waitForTicks(1)
      if (interrupted) throw Error('harvest-interrupted')
      if (bot.blockAt(current.position, false)?.name !== 'air') throw Error('block-not-removed')
      if (count(bot, plan.item) === plan.before + 1) return
    }
    throw Error('pickup-unconfirmed')
  } finally {
    signal.removeEventListener('abort', stop)
    bot.off('health', monitor)
    bot.off('physicsTick', monitor)
    bot.off('forcedMove', stop)
  }
}
module.exports = {harvest}
