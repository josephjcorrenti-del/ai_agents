'use strict'
const {move, firstBlocker} = require('./walk.cjs')

// Reject the entire plan before moving if any leg is already obstructed.
function blocked(bot, from, to) {
  const length = Math.hypot(to.x - from.x, to.z - from.z)
  if (!length) return null
  // Harmless plants have no collision. Every step is one block and settles before the next.
  return firstBlocker(bot, from, (to.x - from.x) / length, (to.z - from.z) / length,
    length, new Set(), 0.15)
}

async function navigate(bot, plan, signal) {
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
  let from = start
  for (let i = 1; i < path.length; i++) {
    const [a, b] = path[i]
    const [u, v] = path[i - 1]
    if (Math.abs(a-u) + Math.abs(b-v) !== 1 || Math.abs(a-x) > (plan.extended === true ? 10 : 5) || Math.abs(b-z) > (plan.extended === true ? 10 : 5)) {
      throw Error('invalid-command')
    }
    const goal = start.clone()
    goal.set(a + 0.5, y, b + 0.5)
    const blocker=blocked(bot, from, goal)
    if (blocker) return {obstructed: true, steps: 0, blocker}
    goals.push(goal)
    from = goal
  }
  const steps = []
  for (const goal of goals) {
    signal.throwIfAborted()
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
module.exports = {navigate}
