'use strict'

const directions = {
  north: [0, -1], east: [1, 0], south: [0, 1], west: [-1, 0]
}
const {classify} = require('./terrain.cjs')
const {safeGround} = require('./ground.cjs')
const distance = (a, b) => Math.hypot(a.x - b.x, a.z - b.z)

// Inspect the entire swept player footprint, including braking space.
function firstBlocker(bot, start, dx, dz, blocks, plants = new Set(), padding = 0.5) {
  const end = start.offset(dx * (blocks + padding), 0, dz * (blocks + padding))
  const low = axis => Math.floor(Math.min(start[axis], end[axis]) - 0.34)
  const high = axis => Math.floor(Math.max(start[axis], end[axis]) + 0.34)
  // Scan from the player outward, including on negative axes.
  const firstX = dx < 0 ? high('x') : low('x')
  const firstZ = dz < 0 ? high('z') : low('z')
  for (let i = 0; i <= high('x') - low('x'); i++) {
    for (let j = 0; j <= high('z') - low('z'); j++) {
      const x = firstX + (dx < 0 ? -i : i)
      const z = firstZ + (dz < 0 ? -j : j)
      for (const [height, layer] of layers) {
        const y = start.y + height
        const point = start.clone()
        point.set(x, y, z)
        const block = bot.blockAt(point, false)
        const decision = classify(block, layer)
        if (decision === 'clear') continue
        // Allow a step directly away from a shallow cut overlapping the starting footprint.
        if (layer === 'floor' && block?.name === 'air' &&
            Math.abs(start.x-x-.5) < .8 && Math.abs(start.z-z-.5) < .8 &&
            (x-Math.floor(start.x))*dx + (z-Math.floor(start.z))*dz < -.97 &&
            safeGround(bot, point, true, start)) continue
        if (decision === 'trial') {
          plants.add(block.name)
          continue
        }
        return {layer, block: block?.name ?? 'unloaded', position: [x, y, z]}
      }
    }
  }
  return null
}

const layers = [[-1, 'floor'], [0, 'feet'], [1, 'head']]

function routeReport(bot, blocks = 5) {
  const start = bot.entity.position.clone()
  if (!bot.entity.onGround || !Number.isInteger(start.y)) return {status: 'unstable-start'}
  const report = {}
  for (const [name, [dx, dz]] of Object.entries(directions)) {
    const plants = new Set()
    const problem = firstBlocker(bot, start, dx, dz, blocks, plants)
    report[name] = problem ?? (plants.size ? {trial: [...plants]} : 'clear')
  }
  return report
}

async function walk(bot, direction, blocks, signal) {
  if (blocks !== 5 || !(direction === 'auto' || Object.hasOwn(directions, direction))) {
    throw Error('invalid-command')
  }
  signal.throwIfAborted()
  const start = bot.entity.position.clone()
  if (!bot.entity.onGround || !Number.isInteger(start.y) || bot.health <= 0) throw Error('unstable-start')
  const candidates = direction === 'auto' ? Object.keys(directions) : [direction]
  const routes = routeReport(bot, blocks)
  const selected = candidates.find(d => routes[d] === 'clear') ??
    candidates.find(d => routes[d]?.trial)
  if (!selected) throw Error('no-clear-route')
  const [dx, dz] = directions[selected]
  const goal = start.offset(dx * blocks, 0, dz * blocks)
  const check = () => firstBlocker(bot, start, dx, dz, blocks)
  return move(bot, goal, signal, check, selected, routes[selected].trial ?? [])
}

// Interrupted, it stops at a whole number of blocks, or with `loose` as soon as it can.
async function move(bot, goal, signal, check, selected, plants = [], halted = null, hurry = false, loose = false) {
  const start = bot.entity.position.clone()
  const initialHealth = bot.health
  let blocks = distance(start, goal)
  const dx = (goal.x - start.x) / blocks
  const dz = (goal.z - start.z) / blocks
  await bot.look(Math.atan2(-dx, -dz), 0, true)
  signal.throwIfAborted()
  if (bot.health < initialHealth || check()) throw Error('route-changed')
  return new Promise((resolve, reject) => {

    let checkpoint = plants.length ? 1 : blocks
    let trialDistance = null
    let best = 0
    let stalled = 0
    let braking = false
    let cut = false
    let stable = 0
    let last = start
    const timeout = setTimeout(() => fail('walk-timeout'), 8000)
    function cleanup() {
      clearTimeout(timeout)
      bot.removeListener('physicsTick', tick)
      bot.removeListener('forcedMove', corrected)
      bot.removeListener('health', checkHealth)
      signal.removeEventListener('abort', cancel)
      bot.clearControlStates()
    }
    function fail(reason) {
      cleanup()
      reject(Error(reason))
    }
    const corrected = () => fail('server-correction')
    const cancel = () => fail('cancelled')
    function checkHealth() {
      if (bot.health < initialHealth) fail('health-dropped')
    }
    function tick() {
      if (bot.health < initialHealth) return fail('health-dropped')
      const p = bot.entity.position
      const forward = (p.x - start.x) * dx + (p.z - start.z) * dz
      const side = (p.x - start.x) * dz - (p.z - start.z) * dx
      if (!Number.isFinite(forward) || !bot.entity.onGround || p.y !== start.y || Math.abs(side) > 0.2 ||
          forward < -0.1 || forward > blocks + 0.25 ||
          check()) return fail('route-changed')
      if (!braking && loose && halted?.()) {
        bot.clearControlStates()
        braking = cut = true
        checkpoint = blocks
      }
      if (!braking && halted?.()) {
        // Shorten the walk to the next block it can still stop on.
        const rest = Math.max(0, Math.floor(blocks - forward - 0.6))
        blocks -= rest
        goal = goal.offset(-dx*rest, 0, -dz*rest)
        checkpoint = blocks
        halted = null
      }
      if (!braking) {
        if (forward >= best + 0.03) {
          best = forward
          stalled = 0
        } else if (++stalled >= 10) return fail('stalled')
      }
      if (!braking && forward >= checkpoint - 0.35) {
        bot.clearControlStates()
        braking = true
      }
      stable = braking && distance(p, last) < 0.002 ? stable + 1 : 0
      last = p.clone()
      if (stable >= (hurry ? 2 : 3)) {
        if (checkpoint < blocks) {
          if (Math.abs(forward - checkpoint) > 0.25) return fail('trial-failed')
          trialDistance = forward
          checkpoint = blocks
          stable = stalled = 0
          braking = false
          bot.setControlState('forward', true)
          return
        }
        if (!cut && distance(p, goal) > 0.25) return fail('outside-tolerance')
        cleanup()
        resolve({direction: selected, plants, trialDistance, cut, blocks: distance(p, start), error: distance(p, goal)})
      }
    }
    signal.addEventListener('abort', cancel, {once: true})
    bot.on('forcedMove', corrected)
    bot.on('health', checkHealth)
    bot.on('physicsTick', tick)
    bot.setControlState('forward', true)
  })
}
module.exports = {walk, routeReport, move, firstBlocker}
