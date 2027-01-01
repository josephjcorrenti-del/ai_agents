'use strict'
const {move, firstBlocker} = require('./walk.cjs')
const {classify} = require('./terrain.cjs')
const {is} = require('./knowledge.cjs')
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

// Beside the way, a wall or a step of one block down does no harm either. Fluids, hazards and deeper drops do.
function harmless(bot, middle) {
  if (footing(bot, middle)) return true
  const [below,floor,feet,head] = [-2,-1,0,1].map(y => bot.blockAt(middle.offset(0,y,0), false))
  if ([below,floor,feet,head].some(b => !b || is('hazard',b))) return false
  if (feet.boundingBox === 'block' || head.boundingBox === 'block') return true // No room for the body.
  if (classify(feet,'feet') === 'blocked' || classify(head,'head') === 'blocked') return false
  if (floor.boundingBox === 'block') return true // Farmland, a slab or anything else that holds him.
  return floor.name === 'air' && classify(below,'floor') === 'clear' && classify(feet,'feet') !== 'blocked' && classify(head,'head') !== 'blocked'
}

// Water beside the way does no harm either: he stays on his own blocks, and out of it he can swim.
function wet(bot, middle) {
  const [floor,feet,head] = [-1,0,1].map(y => bot.blockAt(middle.offset(0,y,0), false))
  return floor?.name === 'water' && classify(feet,'feet') !== 'blocked' && classify(head,'head') !== 'blocked'
}

// How many of the next steps form a straight run over level ground. The lanes on both sides and
// one block past the end must be harmless, so drift and braking stay on checked blocks.
// In danger a single lane has to do. The swept body is still checked on every tick.
function run(bot, from, goals, hurry) {
  const dx = goals[0].x-Math.floor(from.x)-.5, dz = goals[0].z-Math.floor(from.z)-.5
  const open = (base,ahead) => (hurry ? [0] : [-1,0,1]).every(side => {
    const place = base.offset(dx*ahead+dz*side,0,dz*ahead+dx*side)
    return harmless(bot, place) || side !== 0 && wet(bot, place)
  })
  let length = 1
  if (!open(goals[0],-1) || !open(goals[0],0) || !open(goals[0],1)) return 1
  while (length < goals.length && goals[length].x-goals[length-1].x === dx && goals[length].z-goals[length-1].z === dz &&
         open(goals[length],1)) length++
  return length
}

// How many of the next steps a slanting line may replace. Everything between here and there, and one block past
// the end, must be level and sound or, at the edge, harmless, and the line stays within a block of the planned path.
function slant(bot, from, goals) {
  for (let count=goals.length;count>1;count--) {
    const goal = goals[count-1], dx = goal.x-from.x, dz = goal.z-from.z, far = Math.hypot(dx,dz)
    const x = Math.floor(goal.x)-Math.floor(from.x), z = Math.floor(goal.z)-Math.floor(from.z)
    if (!x || !z || goals.slice(0,count).some(p => Math.abs((p.x-from.x)*dz-(p.z-from.z)*dx) > far)) continue
    let sound = true
    for (let i=0;sound && i<=Math.abs(x)+1;i++) for (let j=0;sound && j<=Math.abs(z)+1;j++) {
      sound = (i && j ? footing : harmless)(bot, goal.offset(Math.sign(x)*(1-i),0,Math.sign(z)*(1-j)))
    }
    // From an uneven stance the body may touch what lies beside the start.
    if (sound && !blocked(bot, from, goal)) return count
  }
  return 1
}

// In how many pieces he would walk this, with a stop after each.
const winding = 3
function stretches(bot, from, goals) {
  let pieces = 0
  for (let done=0;done<goals.length;pieces++) {
    const ahead = goals.slice(done)
    done += Math.max(run(bot, from, ahead), slant(bot, from, ahead))
    from = goals[done-1]
  }
  return pieces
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
  const goals = [], plants = new Set()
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
    for (const h of [0,1]) {
      const block = bot.blockAt(goal.offset(0,h,0),false)
      if (classify(block,h ? 'head' : 'feet') === 'trial') plants.add(block.name)
    }
    goals.push(goal)
    from = goal
  }
  if (creep && !halted()) await settle(bot, middle, signal)
  // Where he would stop again and again, as on a winding way along the water, he goes on without stopping.
  if (!plan.hurry && !halted() && stretches(bot, bot.entity.position, goals) >= winding) {
    const {glide,lane} = require('./glide.cjs'), way = path.map(([a,b]) => start.clone().set(a,y,b))
    if (lane(bot, way) === way.length) {
      const watch = ahead => {
        if (signal.aborted) throw Error('cancelled')
        if (ahead.some(p => !footing(bot, p.offset(.5,0,.5)))) throw Error('route-changed')
      }
      const done = await glide(bot, {path:way.map(p => [p.x,p.y,p.z])}, signal, halted, watch)
      return {steps:done.steps, error:done.error, plants:[...plants], ...(done.halted ? {halted:true} : {})}
    }
  }
  let steps = 0, error
  while (steps < goals.length) {
    signal.throwIfAborted()
    // Every run ends in a settled stop on a waypoint, also when it is interrupted.
    if (halted()) return {steps, halted: true}
    const origin = bot.entity.position.clone()
    const ahead = goals.slice(steps), straight = run(bot, origin, ahead, plan.hurry), across = slant(bot, origin, ahead)
    const slanted = across > straight, count = Math.max(across,straight), goal = ahead[count-1]
    const check = () => !bot.entity.onGround || bot.entity.position.y !== y ||
      bot.health < health || blocked(bot, origin, goal) || blocked(bot, bot.entity.position, goal)
    if (bot.health < health) throw Error('health-dropped')
    if (!bot.entity.onGround || origin.y !== y) throw Error('unstable-start')
    const blocker=blocked(bot, origin, goal)
    if (blocker) return {obstructed: true, steps, blocker}
    const step = await move(bot, goal, signal, check, 'waypoint', [], halted, plan.hurry, slanted)
    error = step.error
    if (step.cut) {
      // Between waypoints. Go to the nearest one, over ground that has been checked.
      const at = bot.entity.position, off = p => Math.hypot(p.x-at.x,p.z-at.z)
      const index = ahead.slice(0,count).reduce((best,p,i) => off(p) < off(ahead[best]) ? i : best,0), stop = ahead[index]
      const back = () => bot.health < health || blocked(bot, bot.entity.position, stop)
      if (off(stop) >= .5) await move(bot, stop, signal, back, 'waypoint')
      else if (off(stop) > near) await settle(bot, stop, signal)
      return {steps:steps+index+1, halted: true}
    }
    steps += slanted ? count : Math.max(1, Math.round(step.blocks))
  }
  return {steps, error, plants:[...plants]}
}
// Center before a height change, which needs a tighter stance than walking leaves.
async function center(bot, signal) {
  const middle = bot.entity.position.floored().offset(0.5,0,0.5)
  const {x,y,z} = bot.entity.position
  if (y === middle.y && Math.max(Math.abs(x-middle.x),Math.abs(z-middle.z)) > near && footing(bot,middle)) await settle(bot,middle,signal)
}
module.exports = {navigate, center, settle}
