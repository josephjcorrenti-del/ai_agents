'use strict'
const {move, firstBlocker} = require('./walk.cjs')
const {classify} = require('./terrain.cjs')
const near = 0.1 // Close enough to the middle to keep the body inside its own block.

// Reject the entire plan before moving if any leg is already obstructed.
function blocked(bot, from, to) {
  const length = Math.hypot(to.x - from.x, to.z - from.z)
  if (!length) return null
  // Harmless plants have no collision. Every step is one block and settles before the next.
  return firstBlocker(bot, from, (to.x - from.x) / length, (to.z - from.z) / length,
    length, new Set(), 0.15)
}

// The body may overlap a drop beside the block it stands on. Only the block itself must be sound.
function footing(bot, middle) {
  return ['floor','feet','head'].every((layer,i) =>
    classify(bot.blockAt(middle.offset(0,i-1,0), false), layer) !== 'blocked')
}

// Creep to the middle of the current block. Never leaves that block.
async function settle(bot, middle, signal) {
  const start = bot.entity.position.clone(), health = bot.health
  const left = () => Math.hypot(middle.x-bot.entity.position.x, middle.z-bot.entity.position.z)
  await bot.look(Math.atan2(start.x-middle.x, start.z-middle.z), 0, true)
  signal.throwIfAborted()
  return new Promise((resolve, reject) => {
    let ticks = 0, still = 0, last = bot.entity.position.clone()
    const finish = reason => {
      bot.off('physicsTick', tick)
      bot.off('forcedMove', corrected)
      signal.removeEventListener('abort', cancel)
      bot.clearControlStates()
      if (reason) reject(Error(reason))
      else resolve()
    }
    const corrected = () => finish('server-correction')
    const cancel = () => finish('cancelled')
    function tick() {
      const p = bot.entity.position
      if (bot.health < health) return finish('health-dropped')
      if (!bot.entity.onGround || p.y !== start.y || !footing(bot, middle) ||
          left() > Math.hypot(middle.x-start.x, middle.z-start.z) + 0.02) return finish('route-changed')
      if (++ticks > 60) return finish('stalled')
      const arrived = left() <= near
      bot.setControlState('forward', !arrived)
      still = arrived && p.distanceTo(last) < 0.002 ? still+1 : 0
      last = p.clone()
      if (still >= 4) finish()
    }
    bot.on('physicsTick', tick)
    bot.on('forcedMove', corrected)
    signal.addEventListener('abort', cancel, {once: true})
    bot.setControlState('sneak', true)
    bot.setControlState('forward', true)
  })
}

async function navigate(bot, plan, signal, halted = () => false) {
  const {path, y} = plan
  const start = bot.entity.position.clone()
  const health = bot.health
  if (!Array.isArray(path) || path.length < 2 || path.length > 11 ||
      !path.every(p => Array.isArray(p) && p.length === 2 && p.every(Number.isSafeInteger))) {
    throw Error('invalid-command')
  }
  const [x, z] = path[0]
  if (bot.game?.dimension !== 'overworld' || !bot.entity.onGround || health <= 0 ||
      !Number.isInteger(y) || start.y !== y || Math.floor(start.x) !== x || Math.floor(start.z) !== z) {
    throw Error('start-mismatch')
  }
  if (plan.minimumHealth !== undefined && health < plan.minimumHealth) throw Error('health-dropped')
  const goals = []
  const middle = start.clone()
  middle.set(x + 0.5, y, z + 0.5)
  const off = Math.max(Math.abs(start.x-middle.x), Math.abs(start.z-middle.z))
  let from = start, creep = false
  for (let i = 1; i < path.length; i++) {
    const [a, b] = path[i]
    const [u, v] = path[i - 1]
    if (Math.abs(a-u) + Math.abs(b-v) !== 1 || Math.abs(a-x) > (plan.extended === true ? 10 : 5) || Math.abs(b-z) > (plan.extended === true ? 10 : 5)) {
      throw Error('invalid-command')
    }
    const goal = start.clone()
    goal.set(a + 0.5, y, b + 0.5)
    let blocker=blocked(bot, from, goal)
    if (blocker && i === 1 && off > near && footing(bot, middle)) {
      // A drop under the edge of the body refuses every direction. Judge from the middle instead.
      blocker = blocked(bot, middle, goal)
      creep = !blocker
    }
    if (blocker) return {obstructed: true, steps: 0, blocker}
    goals.push(goal)
    from = goal
  }
  if (creep && !halted()) await settle(bot, middle, signal)
  const steps = []
  for (const goal of goals) {
    signal.throwIfAborted()
    // Every waypoint is a settled stop, so this is the soonest safe place to be interrupted.
    if (halted()) return {steps: steps.length, halted: true}
    const origin = bot.entity.position.clone()
    const check = () => !bot.entity.onGround || bot.entity.position.y !== y ||
      bot.health < health || blocked(bot, origin, goal) || blocked(bot, bot.entity.position, goal)
    if (bot.health < health) throw Error('health-dropped')
    if (!bot.entity.onGround || origin.y !== y) throw Error('unstable-start')
    const blocker=blocked(bot, origin, goal)
    if (blocker) return {obstructed: true, steps: steps.length, blocker}
    const step = await move(bot, goal, signal, check, 'waypoint')
    steps.push(step.error)
  }
  return {steps: steps.length, error: steps.at(-1)}
}
// Center before a height change, which needs a tighter stance than walking leaves.
async function center(bot, signal) {
  const middle = bot.entity.position.floored().offset(0.5,0,0.5)
  const {x,y,z} = bot.entity.position
  if (y === middle.y && Math.max(Math.abs(x-middle.x),Math.abs(z-middle.z)) > near && footing(bot,middle)) await settle(bot,middle,signal)
}
module.exports = {navigate, center}
