'use strict'

const directions = {
  north: [0, -1], east: [1, 0], south: [0, 1], west: [-1, 0]
}
const floors = new Set(['stone', 'dirt', 'grass_block', 'sand', 'red_sand', 'gravel', 'cobblestone',
  'andesite', 'granite', 'diorite', 'sandstone', 'oak_planks', 'deepslate'])
const clear = new Set(['air', 'cave_air'])
// This rule is scoped to the pinned vanilla 1.21.1 block registry.
const hazardousPlants = new Set(['sweet_berry_bush', 'wither_rose'])

function canProbe(block) {
  return block?.material?.split(';').includes('plant') &&
    !hazardousPlants.has(block.name) &&
    block.boundingBox === 'empty' && block.shapes?.length === 0 &&
    String(block.getProperties?.().waterlogged) !== 'true'
}

const distance = (a, b) => Math.hypot(a.x - b.x, a.z - b.z)

// Inspect the entire swept player footprint, including braking space.
function firstBlocker(bot, start, dx, dz, blocks, plants = new Set()) {
  const end = start.offset(dx * (blocks + 0.5), 0, dz * (blocks + 0.5))
  const low = axis => Math.floor(Math.min(start[axis], end[axis]) - 0.34)
  const high = axis => Math.floor(Math.max(start[axis], end[axis]) + 0.34)
  // Scan from the player outward, including on negative axes.
  const firstX = dx < 0 ? high('x') : low('x')
  const firstZ = dz < 0 ? high('z') : low('z')
  for (let i = 0; i <= high('x') - low('x'); i++) {
    for (let j = 0; j <= high('z') - low('z'); j++) {
      const x = firstX + (dx < 0 ? -i : i)
      const z = firstZ + (dz < 0 ? -j : j)
      for (const [height, layer, allowed] of layers) {
        const y = start.y + height
        const point = start.clone()
        point.set(x, y, z)
        const block = bot.blockAt(point, false)
        if (allowed.has(block?.name)) continue
        if (height >= 0 && canProbe(block)) {
          plants.add(block.name)
          continue
        }
        return {layer, block: block?.name ?? 'unloaded', position: [x, y, z]}
      }
    }
  }
  return null
}

const layers = [[-1, 'floor', floors], [0, 'feet', clear], [1, 'head', clear]]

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
  const initialHealth = bot.health
  if (!selected) throw Error('no-clear-route')
  const [dx, dz] = directions[selected]
  const goal = start.offset(dx * blocks, 0, dz * blocks)
  await bot.look(Math.atan2(-dx, -dz), 0, true)
  signal.throwIfAborted()
  return new Promise((resolve, reject) => {
    const plants = routes[selected].trial ?? []
    let checkpoint = plants.length ? 1 : blocks
    let trialDistance = null
    let best = 0
    let stalled = 0
    let braking = false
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
          firstBlocker(bot, start, dx, dz, blocks)) return fail('route-changed')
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
      if (stable >= 8) {
        if (checkpoint < blocks) {
          if (Math.abs(forward - checkpoint) > 0.25) return fail('trial-failed')
          trialDistance = forward
          checkpoint = blocks
          stable = stalled = 0
          braking = false
          bot.setControlState('forward', true)
          return
        }
        if (distance(p, goal) > 0.25) return fail('outside-tolerance')
        cleanup()
        resolve({direction: selected, plants, trialDistance, blocks: distance(p, start), error: distance(p, goal)})
      }
    }
    signal.addEventListener('abort', cancel, {once: true})
    bot.on('forcedMove', corrected)
    bot.on('health', checkHealth)
    bot.on('physicsTick', tick)
    bot.setControlState('forward', true)
  })
}
module.exports = {walk, routeReport}
