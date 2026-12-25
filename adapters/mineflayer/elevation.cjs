'use strict'
const {classify} = require('./terrain.cjs')
const {is} = require('./knowledge.cjs')
const overshoot = 0.2 // Keeps the 0.6 wide body inside the landing cell.
const axes = {west: [-1,0], east: [1,0], north: [0,-1], south: [0,1]}

// A jumping head reaches just into the fourth block above the lower floor. Something solid and harmless there only
// cuts the jump short, and he still gets a fifth of a block above the step.
const bump = block => block?.boundingBox === 'block' && !is('hazard',block) && !is('gravity',block)

function clear(bot, start, end, up) {
  const top = start.y + (up ? 3 : 1)
  for (const base of [start, end]) {
    if (classify(bot.blockAt(base.offset(0,-1,0), false), 'floor') !== 'clear') return false
    for (let y = base.y; y <= top; y++) {
      const block = bot.blockAt(base.offset(0,y-base.y,0), false)
      if (classify(block,'feet') === 'blocked' && !(up && y === top && bump(block))) return false
    }
  }
  return true
}

// `rest` is how many ticks he must stand still at the end. While digging, the longer rest lets drops reach him.
async function elevation(bot, action, direction, signal, pickup = false, depth = 1, rest = 6) {
  if (!Object.hasOwn(axes, direction) || !['up','down'].includes(action)) throw Error('invalid-command')
  // Three blocks still do no harm in the game. Two leaves a margin.
  if (![1,2].includes(depth) || depth === 2 && action === 'up') throw Error('invalid-command')
  signal.throwIfAborted()
  const [dx,dz] = axes[direction]
  const up = action === 'up'
  const initial = bot.entity.position.clone()
  const start = initial.floored()
  const end = start.offset(dx, up ? 1 : -depth, dz)
  const goal = end.offset(0.5,0,0.5)
  // Pickup descent must remain climbable in reverse.
  const routeClear = () => pickup && !up ? clear(bot,end,start,true) : clear(bot,start,end,up)
  const health = bot.health
  const initialRemaining = (goal.x-initial.x)*dx + (goal.z-initial.z)*dz
  if (!bot.entity.onGround || initial.y !== start.y || health <= 0 ||
      initial.distanceTo(start.offset(0.5,0,0.5)) > (pickup ? (up ? .25 : .53) : .15)) throw Error('unstable-start')
  if (!routeClear()) throw Error('unsafe-ledge')
  // Aim at the landing's center, so a sideways offset shrinks on every step.
  await bot.look(Math.atan2(initial.x-goal.x,initial.z-goal.z),0,true)
  signal.throwIfAborted()
  if (!bot.entity.onGround || initial.distanceTo(bot.entity.position) > 0.01 ||
      bot.health < health || !routeClear()) throw Error('route-changed')
  return new Promise((resolve,reject) => {
    let ticks = 0
    let stable = 0
    let braking = false
    let previous = initial
    const timer = setTimeout(() => finish('walk-timeout'), 5000)
    const cancel = () => finish('cancelled')
    const corrected = () => finish('server-correction')
    const damage = () => { if (bot.health < health) finish('health-dropped') }
    function finish(reason) {
      clearTimeout(timer)
      bot.off('forcedMove', corrected)
      bot.off('physicsTick', tick)
      bot.off('health', damage)
      signal.removeEventListener('abort', cancel)
      bot.clearControlStates()
      if (reason) reject(Error(reason))
      else resolve({direction, change: end.y-start.y, error: goal.distanceTo(bot.entity.position)})
    }
    function tick() {
      const p = bot.entity.position
      const remaining = (goal.x-p.x)*dx + (goal.z-p.z)*dz
      const side = (goal.x-p.x)*dz - (goal.z-p.z)*dx
      ticks++
      if (bot.health < health) return finish('health-dropped')
      if (ticks > 65) return finish('stalled')
      if (!routeClear() || Math.abs(side) > 0.18 || remaining < -overshoot ||
          remaining > Math.max(1.18, initialRemaining + .02) || p.y < Math.min(start.y,end.y) || p.y > start.y + 1.3) {
        return finish('route-changed')
      }
      if (up && ticks === 1) bot.setControlState('jump',false)

      if (!up && !braking) bot.setControlState("forward",ticks % 4 === 0)
      // From 0.2 on nothing holds him up any more, and another push would carry him too far.
      if (!braking && remaining <= (up ? 0.40 : 0.199)) {
        bot.clearControlStates()
        braking = true
      }
      stable = braking && bot.entity.onGround && p.distanceTo(previous) < 0.002 ? stable+1 : 0
      previous = p.clone()
      if (stable >= rest) finish(p.y === end.y && Math.max(Math.abs(p.x-goal.x),Math.abs(p.z-goal.z)) <= overshoot ? null : 'outside-tolerance')
    }
    bot.on('health',damage)
    bot.on('forcedMove',corrected)
    bot.on('physicsTick',tick)
    signal.addEventListener('abort',cancel,{once:true})
    if (up) bot.setControlState('jump',true)
    bot.setControlState('forward',true)
  })
}
module.exports = {elevation, clear, bump, scoutTolerance: 0.16}
