'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {EventEmitter} = require('node:events')
const {Vec3} = require('vec3')
const {Physics, PlayerState} = require('prismarine-physics')
const data = require('minecraft-data')('1.21.1')
const Block = require('prismarine-block')('1.21.1')
const {walk} = require('./walk.cjs')
const {promptText} = require('./prompt.cjs')
const {snapshot} = require('./bridge.cjs')

function field(floor = 'stone', plant = 'air') {
  const bot = new EventEmitter()
  bot.version = '1.21.1'
  bot.health = 20
  bot.food = 19
  bot.entity = {position: new Vec3(18.320426936553694, 63, 3.4777379303001243), velocity: new Vec3(0,-0.0784,0),
    onGround: true, yaw: 0, pitch: 0, effects: {}, attributes: {}}
  bot.inventory = {slots: [], items: () => [{name: 'wheat', count: 2, nbt: 'ignored'}]}
  bot.waitForTicks = n => new Promise(done => { const on = () => { if (!--n) { bot.off('physicsTick',on); done() } }; bot.on('physicsTick',on) })
  bot.blockAt = p => {
    const cell = p.floored()
    const vegetation = cell.x === 17 && cell.y === 63 && cell.z === 3
    const name = vegetation ? plant : cell.y < 63 ? floor : 'air'
    const block = Block.fromStateId(data.blocksByName[name].defaultState, 0)
    block.position = p.floored()
    return block
  }
  const physics = Physics(data, {getBlock: bot.blockAt})
  const controls = {forward: false, back:false, left:false, right:false, sprint:false, sneak:false, jump:false}
  bot.look = async yaw => { bot.entity.yaw = yaw }
  bot.clearControlStates = () => { for (const key in controls) controls[key] = false }
  bot.setControlState = (key, value) => { controls[key] = value }
  bot.moving = () => controls.forward || controls.jump || controls.sneak
  bot.tick = () => {
    physics.simulatePlayer(new PlayerState(bot, controls), {getBlock: bot.blockAt}).apply(bot)
    bot.emit('physicsTick')
  }
  return bot
}

for (const direction of ['north', 'south', 'east', 'west','auto']) {
  test('walk and settle on stone ' + direction, async () => {
    const bot = field()
    const result = walk(bot, direction, 5, new AbortController().signal)
    await Promise.resolve()
    for (let i = 0; i < 60; i++) bot.tick()
    const moved = await result
    assert.ok(moved.error <= 0.25)
    assert.equal(bot.moving(), false)
    assert.equal(bot.listenerCount('physicsTick'), 0)
  })
}
for (const reason of ['cancelled', 'server-correction', 'route-changed']) {
  test(reason, async () => {
    const bot = field()
    const control = new AbortController()
    const result = walk(bot, 'auto', 5, control.signal)
    await Promise.resolve()
    assert.equal(bot.moving(), true)
    if (reason === 'cancelled') control.abort()
    if (reason === 'server-correction') bot.emit('forcedMove')
    if (reason === 'route-changed') { bot.blockAt = () => null; bot.emit('physicsTick') }
    await assert.rejects(result, new RegExp(reason))
    assert.equal(bot.moving(), false)
  })
}
test('missing ground and solid wall both prevent movement', async () => {
  for (const name of ['stone','air']) {
    const bot = field()
    bot.blockAt = () => ({name})
    await assert.rejects(walk(bot,'auto',5,new AbortController().signal), /no-clear-route/)
    assert.equal(bot.moving(), false)
  }
})
test('private prompt excludes extra fields', () => {
  assert.doesNotMatch(promptText({user_code:'DEMO-ONLY', token:'DO-NOT-PRINT'}), /DO-NOT-PRINT/)
  assert.throws(() => promptText({}))
})
test('inventory only exposes item names and counts', () => {
  assert.deepEqual(snapshot(field()).inventory, [{name:'wheat',count:2}])
})

test('load the pinned client and check 1.21.1 registration', () => {
  assert.ok(require('mineflayer').testedVersions.includes('1.21.1'))
  assert.equal(data.version.version, 767)
})
test('auto selects east when north has a gap', async () => {
  const bot = field()
  const getBlock = bot.blockAt
  bot.blockAt = point => point.z <= 0 ? null : getBlock(point)
  const result = walk(bot, 'auto', 5, new AbortController().signal)
  await Promise.resolve()
  for (let i = 0; i < 60; i++) bot.tick()
  assert.equal((await result).direction, 'east')
})

const {routeReport} = require('./walk.cjs')
test('reports the closest obstacle on negative axes and distinguishes floor and head', () => {
  const bot = field()
  const terrain = bot.blockAt
  bot.blockAt = p => {
    if (p.z <= 1 && p.y === 64) return {name: 'oak_leaves'}
    if (p.x <= 16 && p.y === 62) return {name: 'water'}
    if (p.x >= 20) return null
    return terrain(p)
  }
  const report = routeReport(bot)
  assert.deepEqual(report.north, {layer:'head', block:'oak_leaves', position:[17,64,1]})
  assert.deepEqual(report.west, {layer:'floor', block:'water', position:[16,62,3]})
  assert.equal(report.east.block, 'unloaded')
  assert.equal(report.south, 'clear')
})
test('same adjacent floor can reject all routes near a block edge', () => {
  const bot = field()
  const terrain = bot.blockAt
  bot.blockAt = p => p.x === 17 && p.z === 3 && p.y === 62 ? {name:'air'} : terrain(p)
  const report = routeReport(bot)
  for (const route of Object.values(report)) assert.deepEqual(route.position,[17,62,3])
  bot.entity.position.x = 18.5
  assert.equal(routeReport(bot).north, 'clear')
})

test('experiment_002: walk and stop on level red sand near a block edge', async () => {
  const bot = field('red_sand')
  assert.deepEqual(Object.values(routeReport(bot)), Array(4).fill('clear'))
  const result = walk(bot, 'auto', 5, new AbortController().signal)
  await Promise.resolve()
  for (let tick = 0; tick < 60; tick++) bot.tick()
  const moved = await result
  assert.ok(moved.error <= 0.25)
  assert.equal(bot.moving(), false)
})

for (const obstacle of ['gap', 'wall']) {
  test('red sand still blocks movement at a ' + obstacle, async () => {
    const bot = field('red_sand')
    const terrain = bot.blockAt
    bot.blockAt = p => p.z === 1 ? {name: obstacle === 'gap' ? 'air' : 'stone'} : terrain(p)
    await assert.rejects(walk(bot, 'north', 5, new AbortController().signal), /no-clear-route/)
    assert.equal(bot.moving(), false)
  })
}

test('experiment_002: dead bush at 17 63 3 allows all routes on flat red sand', async () => {
  const bot = field('red_sand', 'dead_bush')
  assert.deepEqual(bot.blockAt(new Vec3(17, 63, 3)).shapes, [])
  for (const route of Object.values(routeReport(bot))) assert.deepEqual(route.trial, ['dead_bush'])
  const result = walk(bot, 'west', 5, new AbortController().signal)
  await Promise.resolve()
  for (let tick = 0; tick < 60; tick++) bot.tick()
  const moved = await result
  assert.ok(Math.abs(moved.trialDistance - 1) <= 0.25)
  assert.ok(moved.error <= 0.25)
  assert.equal(bot.moving(), false)
})

test('hazards still block the same starting footprint', () => {
  for (const name of ['cactus', 'water', 'lava', 'fire', 'sweet_berry_bush', 'wither_rose', 'powder_snow']) {
    const routes = routeReport(field('red_sand', name))
    for (const route of Object.values(routes)) assert.equal(route.block, name)
  }
})

test('ordinary plants share the trial rule with no per-species approval', async () => {
  for (const plant of ['poppy','dandelion','oak_sapling','blue_orchid']) {
    const bot = field('red_sand', plant)
    const result = walk(bot, 'west', 5, new AbortController().signal)
    await Promise.resolve()
    const transitions = []
    for (let i = 0; i < 80; i++) {
      if (bot.moving() !== transitions.at(-1)) transitions.push(bot.moving())
      bot.tick()
    }
    assert.deepEqual(transitions, [true, false, true, false])
    assert.deepEqual((await result).plants, [plant])
  }
})

for (const reason of ['stalled', 'health-dropped']) {
  test('trial stops on ' + reason, async () => {
    const bot = field('stone', 'poppy')
    const result = walk(bot, 'west', 5, new AbortController().signal)
    await Promise.resolve()
    if (reason === 'stalled') {
      for (let i = 0; i < 10; i++) bot.emit('physicsTick')
    } else {
      bot.health--
      bot.emit('health')
    }
    await assert.rejects(result, new RegExp(reason))
    assert.equal(bot.moving(), false)
    assert.equal(bot.listenerCount('health'), 0)
  })
}

test('a plant cannot substitute for a floor, or override waterlogged state or a collision', () => {
  const bot = field('dead_bush')
  assert.equal(routeReport(bot).west.layer, 'floor')
  for (const props of [{shapes: [[0,0,0,1,1,1]]}, {getProperties: () => ({waterlogged:true})}]) {
    const b = field('stone','poppy')
    const original = b.blockAt
    b.blockAt = p => {
      const block = original(p)
      return block.name === 'poppy' ? Object.assign(block, props) : block
    }
    assert.equal(routeReport(b).west.block, 'poppy')
  }
})

const {classify} = require('./terrain.cjs')
const defaultBlock = name => Block.fromStateId(data.blocksByName[name].defaultState, 0)

test('all 16 dyed terracotta floors have ordinary full support', () => {
  const colors = data.blocksArray.filter(b => /_terracotta$/.test(b.name) && !b.name.includes('glazed'))
  assert.equal(colors.length, 16)
  for (const {name} of colors) assert.equal(classify(defaultBlock(name), 'floor'), 'clear', name)
})

test('the original floor set and other plain surfaces remain walkable', () => {
  for (const name of ['stone','dirt','grass_block','sand','red_sand','gravel','cobblestone',
    'andesite','granite','diorite','sandstone','oak_planks','deepslate','clay','smooth_stone',
    'tuff','calcite','blue_concrete','spruce_planks']) {
    assert.equal(classify(defaultBlock(name), 'floor'), 'clear', name)
  }
})

test('any whole block will do that does no harm', () => {
  for (const name of ['redstone_ore','piston','tnt','suspicious_sand','spruce_log','oak_wood','white_wool','glass','iron_ore',
    'white_glazed_terracotta','furnace','hay_block','pumpkin']) assert.equal(classify(defaultBlock(name), 'floor'), 'clear', name)
  for (const name of ['torch','rail','oak_sign','stone_button','white_banner']) assert.equal(classify(defaultBlock(name), 'feet'), 'trial', name)
  for (const name of ['cobweb','nether_portal','tripwire','fire','kelp','water','sweet_berry_bush']) assert.equal(classify(defaultBlock(name), 'feet'), 'blocked', name)
})

test('unloaded, partial, hazardous and special surfaces stay blocked', () => {
  for (const name of ['water','air','lava','cactus','magma_block','campfire','powder_snow',
    'slime_block','honey_block','ice','packed_ice','blue_ice','oak_slab','soul_sand','oak_leaves']) {
    assert.equal(classify(defaultBlock(name), 'floor'), 'blocked', name)
  }
  assert.equal(classify(null, 'floor'), 'blocked')
  assert.equal(classify({name:'stone'}, 'floor'), 'blocked')
})

test('experiment_002: report a gap beyond yellow terracotta, then walk on level terracotta', async () => {
  const bot = field('yellow_terracotta')
  bot.entity.position.set(18.32041349035407,63,-1.4767221453663506)
  const terrain = bot.blockAt
  bot.blockAt = p => p.z === -6 && p.y === 62 ? {name:'air'} : terrain(p)
  assert.equal(routeReport(bot).north.block, 'air')
  bot.blockAt = terrain
  const result = walk(bot,'north',5,new AbortController().signal)
  await Promise.resolve()
  for (let i = 0; i < 60; i++) bot.tick()
  assert.ok((await result).error < 0.25)
})

const {survey, column} = require('./survey.cjs')
test('survey distinguishes changes in elevation and clearance', () => {
  const scan = (blocks) => column(y => blocks[y] === null ? null : defaultBlock(blocks[y] || 'air'))
  assert.equal(scan({'-1':'yellow_terracotta', 0:'red_sand'}), '+')
  assert.equal(scan({0:'stone', 2:'stone'}), '#')
  assert.equal(scan({0:'stone', 1:'stone'}), '#')
  assert.equal(scan({'-2':'stone'}), '-')
  assert.equal(scan({}), 'v')
  assert.equal(scan({'-2':null}), '?')
  assert.equal(scan({'-1':'water'}), '~')
  assert.equal(scan({'-1':'stone', 0:'dead_bush'}), 'p')
  assert.equal(scan({'-1':'stone', 0:'sweet_berry_bush'}), '!')
  assert.equal(scan({'-1':'magma_block'}), '!')
  assert.equal(scan({'-1':'oak_slab'}), '?')
})
test('survey preserves position and orients east and north at negative Z', () => {
  const position = new Vec3(18.32,63,-1.47)
  const map = survey({entity:{position}, blockAt: p => {
    if (p.x === 23 && p.z === -2 && p.y === 62) return defaultBlock('water')
    if (p.x === 18 && p.z === -7 && p.y === 63) return defaultBlock('red_sand')
    return defaultBlock(p.y < 63 ? 'stone' : 'air')
  }})
  assert.deepEqual(map.center,[18,63,-2])
  assert.equal(map.rows[0], '.....+.....')
  assert.equal(map.rows[5], '..........~')
  assert.equal(position.z, -1.47)
})

const {navigate, center} = require('./navigate.cjs')
const beachPlan = {y: 63, path: [[18,-2],[18,-3],[19,-3],[19,-4],[20,-4],[21,-4],[22,-4],[22,-5],[22,-6]]}
function beachBot() {
  const bot = field('red_sand')
  bot.game = {dimension:'overworld'}
  bot.entity.position.set(18.32041349035407,63,-1.4767221453663506)
  const rows = ['###+#++....','###+++..p.p','##++++..p..','+++++p.....','+#+#.......',
    '++.........','...........','...p.......','.p.........','...........','....p.....~']
  const flat = bot.blockAt
  bot.blockAt = p => {
    const cell = p.floored()
    const symbol = rows[cell.z+7]?.[cell.x-13]
    if (cell.y !== 63 || !['+','#','p'].includes(symbol)) return flat(p)
    const block = defaultBlock(symbol === 'p' ? 'dead_bush' : 'red_sand')
    block.position = cell
    return block
  }
  return bot
}
test('beach physics reaches 22 -6 and releases controls', async () => {
  const bot = beachBot()
  const promise = navigate(bot, beachPlan, new AbortController().signal)
  for (let i=0; i<240; i++) { for (let n=0; n<8; n++) await Promise.resolve(); bot.tick() }
  const result = await promise
  assert.equal(result.steps, 8)
  assert.ok(bot.entity.position.distanceTo(new Vec3(22.5,63,-5.5)) <= 0.25)
  assert.equal(bot.moving(), false)
})
for (const failure of ['start-mismatch','route-changed','cancelled','health-dropped','server-correction']) {
  test('navigation stops for ' + failure, async () => {
    const bot = beachBot()
    const control = new AbortController()
    if (failure === 'start-mismatch') bot.entity.position.x++
    const promise = navigate(bot, beachPlan, control.signal)
    await Promise.resolve()
    if (failure === 'route-changed') { bot.blockAt = () => null; bot.emit('physicsTick') }
    if (failure === 'cancelled') control.abort()
    if (failure === 'health-dropped') { bot.health--; bot.emit('health') }
    if (failure === 'server-correction') bot.emit('forcedMove')
    bot.emit('physicsTick')
    await assert.rejects(promise, new RegExp(failure))
    assert.equal(bot.moving(), false)
  })
}

for (const [plant,crossed] of [['short_grass',true],['fern',true],['sweet_berry_bush',false],['wither_rose',false]]) {
  test('navigation ' + (crossed ? 'crosses ' : 'refuses ') + plant, async () => {
    const bot = field('grass_block', plant)
    bot.game = {dimension:'overworld'}
    const travel = navigate(bot,{y:63,path:[[18,3],[17,3],[16,3]]},new AbortController().signal)
    for (let i=0;i<120;i++) { await Promise.resolve(); bot.tick() }
    const result = await travel
    assert.equal(result.steps,crossed ? 2 : 0)
    assert.equal(!!result.obstructed,!crossed)
    assert.equal(bot.moving(),false)
  })
}
test('grass beside an off-centre start does not block a clear route', async () => {
  const bot = field('grass_block','short_grass')
  bot.game = {dimension:'overworld'}
  const travel = navigate(bot,{y:63,path:[[18,3],[19,3]]},new AbortController().signal)
  for (let i=0;i<60;i++) { await Promise.resolve(); bot.tick() }
  assert.equal((await travel).steps,1)
})
test('navigation preflights the final cell before taking the first step', async () => {
  const bot = beachBot()
  const read = bot.blockAt
  bot.blockAt = p => p.x === 22 && p.z === -6 ? null : read(p)
  assert.deepEqual(await navigate(bot, beachPlan, new AbortController().signal),
    {
      obstructed: true,
      steps: 0,
      blocker: {
        layer: 'floor',
        block: 'unloaded',
        position: [22, 62, -6]
      }
    })
  assert.equal(bot.moving(), false)
})

test('detour cannot start after health loss between connections', async () => {
  const bot = beachBot()
  bot.health--
  await assert.rejects(navigate(bot, {...beachPlan, minimumHealth:20},
    new AbortController().signal), /health-dropped/)
  assert.equal(bot.moving(), false)
})

const {elevation} = require('./elevation.cjs')
function ledge(dx,dz,up,offset=0) {
  const bot = field()
  bot.jumpTicks = 0
  bot.game = {dimension:"overworld"}
  bot.entity.position.set(15.5+dx*offset,63,-1.5+dz*offset)
  bot.blockAt = p => {
    const cell = p.floored()
    const beyond = (cell.x-15)*dx + (cell.z+2)*dz >= 1
    const height = beyond ? (up ? 64 : 62) : 63
    const b = defaultBlock(cell.y < height ? 'red_sand' : 'air')
    b.position = cell
    return b
  }
  return bot
}
async function stepTest(bot,action,direction) {
  const promise = elevation(bot,action,direction,new AbortController().signal)
  await Promise.resolve()
  for (let i=0;i<70;i++) bot.tick()
  try { return await promise } catch (e) { throw Error(e.message+' '+bot.entity.position) }
}
for (const [d,x,z] of [['west',-1,0],['north',0,-1],['south',0,1],['east',1,0]]) {
  for (const action of ['up','down']) {
    test(action+' '+d+' over one block',async () => {
      for (const offset of [0,-0.1,0.1,-0.14,0.14]) {
        const bot = ledge(x,z,action==='up',offset)
        await stepTest(bot,action,d)
        assert.equal(bot.moving(),false)
      }
    })
  }
}
test('Mint approach, climb west, then descend east', async () => {
  const bot = ledge(-1,0,true)
  bot.entity.position.set(18.50142403180813,63,-1.4307412989820718)
  const approaching = navigate(bot,{path:[[18,-2],[17,-2],[16,-2],[15,-2]],y:63},new AbortController().signal)
  for (let i=0; i<85; i++) { await Promise.resolve(); bot.tick() }
  await approaching
  await stepTest(bot,'up','west')
  assert.equal(bot.entity.position.y,64)
  // The bridge centers before every height change.
  await ticks(bot,center(bot,new AbortController().signal))
  await stepTest(bot,'down','east')
  assert.equal(bot.entity.position.y,63)
})
// Ground at x 15 and west of it, a deep drop from x 16 on.
function edge(x, z=-1.5) {
  const bot = field()
  bot.jumpTicks = 0
  bot.game = {dimension:'overworld'}
  bot.entity.position.set(x,63,z)
  bot.blockAt = p => {
    const cell = p.floored()
    const b = defaultBlock(cell.y < (cell.x > 15 ? 58 : 63) ? 'stone' : 'air')
    b.position = cell
    return b
  }
  return bot
}
test('creep back from the edge of a drop before walking away or along it', async () => {
  for (const x of [15.67,15.8,15.98]) for (const path of [[[15,-2],[14,-2],[13,-2]],[[15,-2],[15,-3],[15,-4]]]) {
    const bot = edge(x), far = []
    const travel = navigate(bot,{path,y:63},new AbortController().signal)
    let done = false
    travel.then(() => { done = true },() => { done = true })
    for (let i=0; i<400 && !done; i++) { await Promise.resolve(); bot.tick(); far.push(bot.entity.position.x) }
    await travel
    assert.equal(bot.entity.position.y,63)
    assert.ok(Math.max(...far) <= x+0.001)
    assert.ok(Math.abs(bot.entity.position.x-path.at(-1)[0]-.5) <= .25)
    assert.equal(bot.moving(),false)
  }
})
async function ticks(bot, travel, each = () => {}) {
  let done = false, n = 0
  travel.then(() => { done = true },() => { done = true })
  while (!done && n < 600) { await Promise.resolve(); await Promise.resolve(); if (!done) { bot.tick(); each(++n) } }
  return n
}
const straight = (from,to) => Array.from({length:from-to+1},(_,i) => [from-i,-2])
test('open ground is crossed in one run, ground beside a drop block by block', async () => {
  const used = {}
  for (const [name,drop] of [['open',99],['beside',-3]]) {
    const bot = edge(12.5), read = bot.blockAt
    // Optional drop along the north side of the whole lane.
    bot.blockAt = p => { const b = p.floored().z === drop && p.y < 63 ? defaultBlock('air') : read(p); b.position = p.floored(); return b }
    const travel = navigate(bot,{path:straight(12,7),y:63},new AbortController().signal)
    used[name] = await ticks(bot,travel)
    assert.equal((await travel).steps,5)
    assert.ok(Math.abs(bot.entity.position.x-7.5) <= .25)
  }
  assert.ok(used.open*2 < used.beside,JSON.stringify(used))
})
test('a run ends early at a waypoint when interrupted at any moment', async () => {
  for (let at=1; at<40; at+=3) {
    const bot = edge(12.5)
    let now = 0, seen
    const travel = navigate(bot,{path:straight(12,7),y:63},new AbortController().signal,() => now >= at)
    await ticks(bot,travel,n => { now = n; if (n === at) seen = bot.entity.position.x })
    const {steps,halted} = await travel, x = bot.entity.position.x
    assert.ok(Math.abs(x-(12.5-steps)) <= .25,`${at}: ${x} after ${steps}`)
    assert.ok(seen === undefined || seen-x <= 2,`${at}: slid ${seen-x}`) // It may have arrived before.
    assert.equal(halted === true,steps < 5)
    assert.equal(bot.moving(),false)
  }
})
// Level ground at y 63, with some columns changed: a height for the ground, or the name of a block at foot height.
function patch(changes) {
  const bot = edge(12.5), read = bot.blockAt
  bot.blockAt = p => {
    const cell = p.floored(), change = changes[cell.x+','+cell.z]
    if (change === undefined && cell.x <= 15) return read(p)
    const name = change === undefined || typeof change === 'number' ? (cell.y < (change ?? 63) ? 'stone' : 'air')
      : cell.y === 63 ? change : cell.y < 63 ? 'stone' : 'air'
    const b = defaultBlock(name)
    b.position = cell
    return b
  }
  return bot
}
const stairs = [[12,-2],[11,-2],[11,-3],[10,-3],[10,-4],[9,-4],[9,-5],[8,-5],[8,-6]]
async function crossing(bot, path, halted) {
  const travel = navigate(bot,{path,y:63},new AbortController().signal,halted)
  let lowest = 63
  const used = await ticks(bot,travel,() => { lowest = Math.min(lowest,bot.entity.position.y) })
  assert.equal(bot.moving(),false)
  assert.equal(lowest,63)
  return {used,result:await travel}
}
test('a staircase over open ground is cut short, but not over a hole or lava in between', async () => {
  const open = await crossing(patch({}),stairs)
  assert.equal(open.result.steps,8)
  assert.ok(open.used < 50,String(open.used))
  for (const change of [50,'lava']) {
    // Beside the staircase, inside the corners he would cut.
    const bot = patch({'12,-3':change,'11,-4':change,'10,-5':change,'9,-6':change}), kept = await crossing(bot,stairs)
    assert.equal(kept.result.steps,8)
    assert.ok(kept.used > open.used*2,change+' '+kept.used)
    assert.ok(bot.entity.position.distanceTo(new Vec3(8.5,63,-5.5)) <= .25)
  }
})
test('a slanting run ends at a waypoint when interrupted at any moment', async () => {
  for (let at=1; at<50; at+=2) {
    const bot = patch({})
    let now = 0
    bot.on('physicsTick',() => { now++ })
    const {result:{steps,halted}} = await crossing(bot,stairs,() => now >= at), [x,z] = stairs[steps]
    assert.ok(bot.entity.position.distanceTo(new Vec3(x+.5,63,z+.5)) <= .25,`${at}: ${bot.entity.position} after ${steps}`)
    assert.ok(halted === true || steps === 8)
  }
})
test('walls, steps and low leaves beside the way do not slow a run, deep drops and lava do', async () => {
  const lane = change => patch(Object.fromEntries(straight(12,7).map(([x]) => [x+',-3',change])))
  const plain = (await crossing(patch({}),straight(12,7))).used
  for (const change of [64,62,'oak_leaves','oak_log']) assert.equal((await crossing(lane(change),straight(12,7))).used,plain,String(change))
  for (const change of [50,'lava','cactus','magma_block']) {
    assert.ok((await crossing(lane(change),straight(12,7))).used > plain*1.5,String(change))
  }
})
test('water beside the way does not slow a run, and he does not fall in', async () => {
  const plain = (await crossing(patch({}),straight(12,7))).used
  for (const rows of [[-3],[-1],[-3,-1]]) {
    const bot = patch({}), read = bot.blockAt
    bot.blockAt = p => {
      const c = p.floored()
      if (c.y !== 62 || !rows.includes(c.z)) return read(p)
      const b = defaultBlock('water')
      b.position = c
      return b
    }
    const wet = await crossing(bot,straight(12,7))
    assert.equal(wet.used,plain,rows.join())
    assert.equal(wet.result.steps,5)
  }
})
test('a winding way along the water is walked without a stop at every corner', async () => {
  const shore = () => {
    const bot = patch({}), read = bot.blockAt
    // Water on both sides, and only the way itself is firm.
    bot.blockAt = p => {
      const c = p.floored()
      if (c.y !== 62 || stairs.some(([x,z]) => x === c.x && z === c.z)) return read(p)
      const b = defaultBlock('water')
      b.position = c
      return b
    }
    return bot
  }
  const open = await crossing(patch({}),stairs), wet = await crossing(shore(),stairs)
  assert.equal(wet.result.steps,8)
  assert.ok(wet.used < open.used*1.6,`${wet.used} ${open.used}`)
  for (let at=1; at<40; at+=3) {
    const bot = shore()
    let now = 0
    bot.on('physicsTick',() => { now++ })
    const {result:{steps}} = await crossing(bot,stairs,() => now >= at), [x,z] = stairs[steps]
    assert.ok(bot.entity.position.distanceTo(new Vec3(x+.5,63,z+.5)) <= .25,`${at}: ${bot.entity.position} after ${steps}`)
  }
})
test('stepping down works from every place he may start on', async () => {
  for (let offset=-.145; offset<.15; offset+=.005) await stepTest(ledge(-1,0,false,offset),'down','west')
})
test('no creeping when the route itself leads over the drop, or the body stands past the edge', async () => {
  const bot = edge(15.8)
  const over = await navigate(bot,{path:[[15,-2],[16,-2]],y:63},new AbortController().signal)
  assert.equal(over.obstructed,true)
  assert.equal(over.steps,0)
  assert.equal(bot.entity.position.x,15.8)
  const past = edge(16.2)
  assert.equal((await navigate(past,{path:[[16,-2],[15,-2]],y:63},new AbortController().signal)).obstructed,true)
  assert.equal(past.moving(),false)
})
test('creeping stops on cancellation, damage and server corrections', async () => {
  for (const reason of ['cancelled','health-dropped','server-correction']) {
    const bot = edge(15.8), control = new AbortController()
    const travel = navigate(bot,{path:[[15,-2],[14,-2]],y:63},control.signal)
    const refused = assert.rejects(travel,new RegExp(reason))
    await Promise.resolve(); bot.tick(); await Promise.resolve(); bot.tick()
    if (reason === 'cancelled') control.abort()
    else if (reason === 'server-correction') bot.emit('forcedMove')
    else { bot.health--; bot.tick() }
    await refused
    assert.equal(bot.moving(),false)
  }
})
test('reject low ceilings, missing landing and excessive drops', async () => {
  for (const action of ['up','down']) {
    const bot = ledge(-1,0,action==='up')
    const read = bot.blockAt
    bot.blockAt = p => p.y === (action==='up' ? 66 : 61) ? null : read(p)
    await assert.rejects(stepTest(bot,action,'west'),/unsafe-ledge/)
    assert.equal(bot.moving(),false)
  }
})
for (const reason of ['cancelled','health-dropped','route-changed','server-correction']) {
  test('climb releases controls on '+reason, async () => {
    const bot = ledge(-1,0,true)
    const controller = new AbortController()
    const attempt = elevation(bot,'up','west',controller.signal)
    await Promise.resolve()
    if (reason === 'cancelled') controller.abort()
    if (reason === 'health-dropped') { bot.health--; bot.emit('health') }
    if (reason === 'route-changed') { bot.blockAt = () => null; bot.emit('physicsTick') }
    if (reason === 'server-correction') bot.emit('forcedMove')
    await assert.rejects(attempt,new RegExp(reason))
    assert.equal(bot.moving(),false)
  })
}

const {resources} = require('./resources.cjs')
test('resource scan distinguishes raised red sand from footing and locates bushes', () => {
  const bot = beachBot()
  const start = bot.entity.position.clone()
  const scan = resources(bot)
  assert.ok(scan.surfaces.red_sand > 50)
  assert.ok(scan.targets.some(t => t.name === 'dead_bush' && t.position.join() === '18,63,-4'))
  assert.ok(scan.targets.some(t => t.name === 'red_sand' && t.position.join() === '14,63,-2'))
  assert.ok(scan.targets.every(t => t.position[1] === 63))
  assert.equal(bot.entity.position.distanceTo(start), 0)
  assert.equal(bot.moving(), false)
})
test('unloaded terrain has no candidates', () => {
  const bot = field()
  bot.blockAt = () => null
  const scan = resources(bot)
  assert.deepEqual(scan.targets, [])
  assert.deepEqual(scan.surfaces, {})
})

const {harvest} = require('./harvest.cjs')
const digPlan = {target:[14,63,-2], approach:[15,-2], minimumHealth:20, before:0}
function digBot() {
  const bot = ledge(-1,0,true)
  bot.game.gameMode = 'survival'
  bot.inventory.emptySlotCount = () => 36
  bot.canDigBlock = () => true
  bot.lookAt = async () => {}
  const target = new Vec3(...digPlan.target)
  bot.blockAtCursor = () => bot.blockAt(target)
  bot.digs = 0
  bot.waitForTicks = async () => {}
  bot.dig = async block => {
    assert.ok(target.equals(block.position))
    bot.digs++
    const read = bot.blockAt
    bot.blockAt = p => p.equals(target) ? defaultBlock('air') : read(p)
    bot.inventory.items = () => [{name:'red_sand', count:1}]
  }
  return bot
}
test('single adjacent red sand dig with pickup',async () => {
  const bot = digBot()
  await harvest(bot,digPlan,new AbortController().signal)
  assert.equal(bot.digs,1)
  assert.equal(bot.moving(),false)
})
test('do not dig with invalid approach, tool, blocked view, water, overhead load or changed target',async () => {
  for (const change of [
    bot => { bot.heldItem = {name:'stick'} },
    bot => { bot.entity.position.x++ },
    bot => { bot.blockAtCursor = () => null },
    bot => { bot.inventory.emptySlotCount = () => 0 },
    bot => { bot.game.gameMode = 'creative' },
    bot => { bot.lookAt = async () => { bot.blockAt = () => null } },
    bot => { bot.lookAt = async () => { bot.health-- } },
    bot => { bot.blockAt = override(bot, [14,64,-2], 'sand') },
    bot => { bot.blockAt = override(bot, [14,63,-3], 'water') }
  ]) {
    const bot = digBot()
    change(bot)
    await assert.rejects(harvest(bot,digPlan,new AbortController().signal))
    assert.equal(bot.digs,0)
  }
})
function override(bot,coords,name) {
  const read = bot.blockAt
  return p => p.equals(new Vec3(...coords)) ? defaultBlock(name) : read(p)
}
test('missing pickup never retries the dig',async () => {
  const bot = digBot()
  const dig = bot.dig
  bot.dig = async block => { await dig(block); bot.inventory.items = () => [] }
  await assert.rejects(harvest(bot,digPlan,new AbortController().signal), /pickup-unconfirmed/)
  assert.equal(bot.digs,1)
})

test('scout a blocked trunk column without moving or including buried logs', () => {
  const bot = beachBot()
  const center = bot.entity.position.floored()
  const trunk = center.offset(2, 0, 0)
  const read = bot.blockAt.bind(bot)
  bot.blockAt = p => (p.x === trunk.x && p.z === trunk.z) || p.equals(center.offset(-1, -1, 0))
    ? {...read(p), name: 'oak_log', boundingBox: 'block', shapes: [[0,0,0,1,1,1]]}
    : read(p)
  const scan = resources(bot)
  assert.deepEqual(scan.logs, [{name:'oak_log', position:[trunk.x, trunk.y, trunk.z]}])
  assert.equal(bot.moving(), false)
})

test('elevated wood outranks foliage in its column and stays separate from targets', () => {
  const bot = field()
  const read = bot.blockAt
  bot.blockAt = p => {
    if (p.z === 3 && p.x === 19 && p.y === 68) return {name: 'oak_log'}
    if (p.z === 3 && [19,20].includes(p.x) && p.y === 67) return {name: 'oak_leaves'}
    if (p.y === 70) return {name: 'oak_log'}
    return read(p)
  }
  const scan = resources(bot)
  assert.deepEqual(scan.clues, [
    {name:'oak_log', position:[19,68,3]}, {name:'oak_leaves', position:[20,67,3]}
  ])
  assert.deepEqual(scan.logs, [])
})

const {vision} = require('./vision.cjs')
function eyes(yaw, read) {
  return vision({entity: {position: new Vec3(-214.727, 64, 154.434), yaw},
    blockAt: p => read(p) ?? {name: 'air'}})
}
test('west-facing view detects distant azalea foliage but excludes rear and beyond range', () => {
  const view = eyes(Math.PI/2, p => {
    if (p.x === -230 && p.y === 68 && p.z === 154) return {name:'flowering_azalea_leaves'}
    if (p.x > -210 || p.x < -240 || p.z > 160 && p.x > -217) return {name:'oak_log'}
  })
  assert.equal(view.bearing, 270)
  assert.deepEqual(view.hits, [{name:'flowering_azalea_leaves',position:[-230,68,154]}])
})
test('wall and unloaded columns interrupt sight lines', () => {
  for (const wall of [{name:'sand', boundingBox:'block'}, false]) {
    const view = eyes(0, p => p.z === 150 ? wall : p.z === 145 ? {name:'oak_log'} : undefined)
    assert.deepEqual(view.hits, [])
    assert.equal(view.incomplete, !wall)
  }
})
test('forward log at foot height and leaf-covered trunk remain distinct', () => {
  const view = eyes(0, p => {
    if (p.z === 151 && p.y === 64) return {name:'oak_log'}
    if (p.z === 151 && p.y === 65) return {name:'azalea_leaves'}
  })
  assert.ok(view.hits.some(h => h.name === 'oak_log'))
  assert.ok(view.hits.some(h => h.name === 'azalea_leaves'))
})

const {checkApproach} = require('./approach.cjs')
test('Mint oak approach follows a ledge and stops beside the trunk', async () => {
  const bot = ledge(-1,0,false)
  bot.entity.position.set(-214.501,64,159.559)
  bot.time = {isDay:true}
  bot.blockAt = p => {
    const c = p.floored()
    const trunk = c.x === -219 && c.z === 163 && c.y >= 63
    const floor = c.x <= -217 || (c.x === -216 && c.z > 159) ? 63 : 64
    const b = defaultBlock(trunk ? 'oak_log' : c.y < floor ? 'sand' : 'air')
    b.position = c
    return b
  }
  async function leg(path,y) {
    const travel = navigate(bot,{path,y},new AbortController().signal)
    for (let i=0;i<180;i++) { await Promise.resolve(); bot.tick() }
    assert.equal((await travel).steps,path.length-1)
  }
  await leg([[-215,159],[-216,159]],64)
  await stepTest(bot,'down','west')
  await leg([[-217,159],[-217,160],[-217,161],[-217,162],[-218,162],[-219,162]],63)
  assert.equal(bot.moving(),false)
  const plan = {logPosition:[-219,64,163],logName:'oak_log',stand:[-219,63,162]}
  bot.lookAt = async () => {}
  bot.blockAtCursor = () => bot.blockAt(new Vec3(...plan.logPosition))
  await checkApproach(bot,plan)
  bot.blockAtCursor = () => null
  await assert.rejects(checkApproach(bot,plan),/no-sight/)
  await assert.rejects(checkApproach(bot,{...plan,logName:'birch_log'}),/log-changed/)
  await assert.rejects(checkApproach(bot,{...plan,start:[0,63,0]}),/start-mismatch/)
  bot.time.isDay = false
  await assert.rejects(checkApproach(bot,{...plan,daylightOnly:true}),/daylight-required/)
})

const oakPlan = {item:'oak_log',target:[-219,64,163],approach:[-219,162],minimumHealth:20,before:0}
function oakBot() {
  const bot = digBot()
  bot.time = {isDay:true}
  bot.entity.position.set(-218.43384,63,162.5007)
  bot.inventory.items = () => []
  const target = new Vec3(...oakPlan.target)
  bot.blockAt = p => {
    const trunk = p.x === -219 && p.z === 163
    const b = defaultBlock(p.y < 63 ? 'sand' : trunk ? 'oak_log' : 'air')
    b.position = p
    return b
  }
  bot.blockAtCursor = () => bot.blockAt(target)
  bot.dig = async b => {
    assert.ok(b.position.equals(target))
    bot.digs++
    const read = bot.blockAt
    bot.blockAt = p => p.equals(target) ? defaultBlock('air') : read(p)
    bot.inventory.items = () => [{name:'oak_log',count:1}]
  }
  return bot
}
test('one oak dig preserves base and upper trunk', async () => {
  const bot = oakBot()
  await harvest(bot,oakPlan,new AbortController().signal)
  assert.equal(bot.digs,1)
  for (const y of [63,65]) assert.equal(bot.blockAt(new Vec3(-219,y,163)).name,'oak_log')
  await assert.rejects(harvest(bot,oakPlan,new AbortController().signal))
  assert.equal(bot.digs,1)
})
test('reject night, missing trunk, wrong aim and side water before oak dig', async () => {
  for (const change of [
    b => {b.time.isDay=false},
    b => {b.blockAtCursor=()=>null},
    b => {b.blockAt=override(b,[-219,65,163],'air')},
    b => {b.blockAt=override(b,[-219,63,163],'air')},
    b => {b.blockAt=override(b,[-218,64,163],'water')}
  ]) {
    const bot = oakBot()
    change(bot)
    await assert.rejects(harvest(bot,oakPlan,new AbortController().signal))
    assert.equal(bot.digs,0)
  }
})

test('empty hand selection preserves held log and never substitutes red sand', async () => {
  const bot = digBot()
  bot.time = {isDay:true}
  bot.QUICK_BAR_START = 36
  bot.inventory.slots = Array(45).fill(null)
  bot.inventory.slots[36] = bot.heldItem = {name:'oak_log'}
  bot.setQuickBarSlot = slot => {bot.heldItem = bot.inventory.slots[36+slot]}
  await assert.rejects(harvest(bot,{...digPlan,item:'sand',daylightOnly:true},
    new AbortController().signal),/unsafe-target/)
  assert.equal(bot.inventory.slots[36].name,'oak_log')
  assert.equal(bot.heldItem,null)
  assert.equal(bot.digs,0)
})

const {groundOptions} = require('./ground.cjs')
const groundPlan = {...digPlan, item:'sand', ground:true, daylightOnly:true,
  target:[-211,63,140], approach:[-211,139]}
function shore() {
  const bot = digBot()
  bot.entity.position = new Vec3(-210.52591203203346,64,139.98047361786962)
  bot.time = {isDay:true}
  const cut = new Vec3(...groundPlan.target)
  bot.blockAt = p => {
    const block = defaultBlock(p.y >= 64 || (bot.digs && p.equals(cut)) ? 'air' : 'sand')
    block.position = p
    return block
  }
  bot.blockAtCursor = () => bot.blockAt(cut)
  bot.dig = async () => { bot.digs++ }
  return bot
}
test('Mint edge position preserves support and permits retreat only away from cut', async () => {
  const bot = shore()
  const report = require('./walk.cjs').routeReport
  assert.deepEqual(groundOptions(bot), [{name:'sand',position:groundPlan.target}])
  bot.inventory.items = () => bot.digs ? [{name:'sand',count:1}] : []
  await harvest(bot,groundPlan,new AbortController().signal)
  assert.equal(bot.digs,1)
  assert.equal(report(bot).north,'clear')
  for (const dir of ['south','east','west']) assert.equal(report(bot)[dir].block,'air')
})
test('reject missing support, flooded sides, overhead load and blocked exit', async () => {
  for (const [coords,name] of [
    [[-211,62,140],'air'],[[-212,63,140],'water'],[[-211,63,141],'lava'],
    [[-211,64,140],'sand'],[[-211,65,138],'stone'],[[-211,62,139],'air'],
    [[-211,63,138],null]
  ]) {
    const bot = shore()
    const read = bot.blockAt
    bot.blockAt = p => p.equals(new Vec3(...coords)) ? (name && defaultBlock(name)) : read(p)
    assert.deepEqual(groundOptions(bot),[])
    await assert.rejects(harvest(bot,groundPlan,new AbortController().signal))
    assert.equal(bot.digs,0)
  }
})
test('ground orders reject center, night and terrain changes during aim', async () => {
  for (const change of [
    (b,p) => { p.target = [-211,63,139] },
    b => { b.time.isDay = false },
    b => { b.lookAt = async () => { b.entity.position.z += .03 } }
  ]) {
    const bot = shore()
    const plan = {...groundPlan}
    change(bot,plan)
    await assert.rejects(harvest(bot,plan,new AbortController().signal))
    assert.equal(bot.digs,0)
  }
})
test('ground cut without pickup stops after one dig', async () => {
  const bot = shore()
  await assert.rejects(harvest(bot,groundPlan,new AbortController().signal),/pickup-unconfirmed/)
  assert.equal(bot.digs,1)
})

function droppedSand(offset, name='sand') {
  const bot = shore()
  bot.entity.position.z = 139.5 + offset
  bot.entities = {}
  const cut = new Vec3(...groundPlan.target)
  bot.blockAt = p => {
    const cell = p.floored()
    const b = defaultBlock(cell.y >= 64 || (bot.digs && cell.equals(cut)) ? 'air' : 'sand')
    b.position = cell
    return b
  }
  bot.dig = async () => {
    bot.digs++
    bot.entities[7] = {id:7,position:cut.offset(.5,.1,.5),getDroppedItem:()=>({name,count:1})}
  }
  bot.inventory.items = () => bot.picked ? [{name:'sand',count:1}] : []
  bot.on('physicsTick', () => {
    if (bot.entity.position.y === 63 && !bot.miss) bot.picked = true
  })
  return bot
}

async function runPickup(bot) {
  const timer = setInterval(() => bot.tick(),1)
  try { await harvest(bot,groundPlan,new AbortController().signal) }
  finally { clearInterval(timer) }
}
test('new mined drop in a single-cell pit is collected and Adam climbs back',async () => {
  for (const offset of [.48047361786962,0,-.14,.14,.25,.35]) {
    const bot = droppedSand(offset)
    await runPickup(bot)
    assert.equal(bot.picked,true)
    assert.equal(bot.digs,1)
    assert.equal(bot.moving(),false)
    assert.deepEqual(bot.entity.position.floored(),new Vec3(-211,64,139))
  }
})
test('missed pickup still exits the pit without digging again',async () => {
  const bot = droppedSand(0)
  bot.miss = true
  await assert.rejects(runPickup(bot),/pickup-unconfirmed/)
  assert.equal(bot.entity.position.y,64)
  assert.equal(bot.digs,1)
})
test('old, unrelated or distant items never trigger descent',async () => {
  for (const kind of ['old','wrong','distant']) {
    const bot = droppedSand(0,kind === 'wrong' ? 'stick' : 'sand')
    if (kind === 'old') bot.entities[7] = {id:7}
    if (kind === 'distant') {
      const dig = bot.dig
      bot.dig = async () => { await dig(); bot.entities[7].position.x++ }
    }
    await assert.rejects(runPickup(bot),/pickup-unconfirmed/)
    assert.equal(bot.picked,undefined)
    assert.equal(bot.entity.position.y,64)
    assert.equal(bot.digs,1)
  }
})
test('no cut when jump back would hit the ceiling',async () => {
  const bot = droppedSand(0)
  const read = bot.blockAt
  bot.blockAt = p => p.y === 66 ? defaultBlock('stone') : read(p)
  await assert.rejects(runPickup(bot),/harvest-precondition/)
  assert.equal(bot.digs,0)
})

const {craft: craftInventory} = require('./craft.cjs')
const plankPlan = {ingredient:'oak_log', used:1, product:'oak_planks', made:4,
  before:{oak_log:1}, after:{oak_planks:4}, minimumHealth:20}
function craftingBot() {
  const bot = digBot()
  bot.registry = data
  bot.time = {isDay:true}
  require('./craft-fixture.cjs').installGrid(bot,{oak_log:1})
  require('mineflayer/lib/plugins/craft')(bot)
  bot.rejectResult = true
  return bot
}

test('crafting rejects night, inventory drift, occupied cursor and unavailable recipes',async () => {
  for (const change of [
    b => { b.time.isDay = false },
    b => { b.inventory.items = () => [] },
    b => { b.inventory.selectedItem = {name:'sand'} },
    b => { b.inventory.emptySlotCount = () => 0 },
    b => { b.recipesFor = () => [] }
  ]) {
    const bot = craftingBot()
    change(bot)
    await assert.rejects(craftInventory(bot,plankPlan,new AbortController().signal),
      /craft-blocked|daylight-required|recipe-unavailable/)
    assert.equal(bot.crafts,0)
  }
})
test('missing inventory update stops after a single craft',async () => {
  const bot = craftingBot()
  await assert.rejects(craftInventory(bot,plankPlan,new AbortController().signal),/craft-unconfirmed/)
  assert.equal(bot.crafts,1)
})
test('recipe must consume the selected ingredient',async () => {
  const bot = craftingBot()
  await assert.rejects(craftInventory(bot,{...plankPlan,ingredient:'birch_log'},
    new AbortController().signal),/recipe-unavailable/)
  assert.equal(bot.crafts,0)
})

test('Mint gap at Y64 permits only the visible Y65 cut with retained base',async () => {
  const plan = {...oakPlan, upper:true, target:[-219,65,163],approach:[-220,163]}
  const target = new Vec3(...plan.target)
  for (const hazard of ['water','sand','missing','closed','aim',null]) {
    const bot = oakBot()
    bot.entity.position.set(-219.495289,63,163.45425)
    const read = bot.blockAt
    bot.blockAt = p => {
      if (p.equals(target) && bot.digs) return defaultBlock('air')
      if (p.equals(target.offset(0,-1,0))) return defaultBlock(hazard==='closed'?'oak_log':'air')
      if (p.equals(target.offset(0,-2,0)) && hazard==='missing') return defaultBlock('air')
      if (p.equals(target.offset(0,1,0)) && hazard==='sand') return defaultBlock('sand')
      if (p.equals(target.offset(-1,0,0))) return defaultBlock(hazard==='water'?'water':'azalea_leaves')
      return read(p)
    }
    bot.blockAtCursor = () => hazard==='aim' ? null : bot.blockAt(target)
    bot.dig = async b => {
      assert.ok(b.position.equals(target))
      bot.digs++
      bot.inventory.items = () => [{name:'oak_log',count:1}]
    }
    const attempt = harvest(bot,plan,new AbortController().signal)
    if (hazard) await assert.rejects(attempt)
    else await attempt
    assert.equal(bot.digs,hazard ? 0 : 1)
  }
})

test('Mint canopy blocks center aim but permits one verified underside dig',async () => {
  const WorldSync = require('prismarine-world/src/worldsync')
  const bot = oakBot()
  const target = new Vec3(-219,65,163)
  const plan = {...oakPlan, upper:true, target:[-219,65,163],approach:[-220,163]}
  bot.entity.position.set(-219.49528918427757,63,163.4542536760578)
  Object.assign(bot.entity,{height:1.8,eyeHeight:1.62})
  const read = bot.blockAt
  bot.blockAt = p => {
    let b = read(p)
    if (p.equals(target.offset(-1,0,0))) b = defaultBlock('azalea_leaves')
    if (p.equals(target.offset(0,-1,0)) || (bot.digs && p.equals(target))) b = defaultBlock('air')
    b.position = p
    return b
  }
  bot.world = {getBlock:bot.blockAt,raycast:WorldSync.prototype.raycast}
  require('mineflayer/lib/plugins/ray_trace')(bot)
  bot.lookAt = async point => {
    const d = point.minus(bot.entity.position.offset(0,bot.entity.eyeHeight,0))
    bot.entity.yaw = Math.atan2(-d.x,-d.z)
    bot.entity.pitch = Math.atan2(d.y,Math.hypot(d.x,d.z))
  }
  await bot.lookAt(target.offset(.5,.5,.5))
  assert.equal(bot.blockAtCursor(4).name,'azalea_leaves')
  bot.dig = async b => {
    assert.ok(b.position.equals(target))
    assert.equal(bot.blockAtCursor(4).name,'oak_log')
    bot.digs++
    bot.inventory.items = () => [{name:'oak_log',count:1}]
  }
  await harvest(bot,plan,new AbortController().signal)
  assert.equal(bot.digs,1)
})

test('no predicted craft when server output is absent',async () => {
  const bot = craftingBot()
  bot.noOutput = true
  await assert.rejects(craftInventory(bot,plankPlan,new AbortController().signal),/craft-output-mismatch/)
  assert.equal(bot.crafts,0)
})
test('craft one batch and return spare logs before taking the server result',async () => {
  const bot = craftingBot()
  bot.rejectResult = false
  require('./craft-fixture.cjs').installGrid(bot,{oak_log:3})
  await craftInventory(bot,{...plankPlan,before:{oak_log:3},after:{oak_log:2,oak_planks:4}},
    new AbortController().signal)
  assert.equal(bot.crafts,1)
  assert.equal(bot.inventory.selectedItem,null)
})

const facilities = require('./station.cjs')
function stationField() {
  const bot = field()
  bot.entity.position = new Vec3(.5,64,.5)
  bot.blockAt = p => Object.assign(defaultBlock(p.y < 64 ? 'sand' : 'air'),{position:p})
  return bot
}
test('placement avoids player overlap, gaps and other entities', () => {
  const bot = stationField()
  const east = new Vec3(1,64,0)
  assert.equal(facilities.site(bot,east),true)
  bot.entity.position.x = .95
  assert.equal(facilities.site(bot,east),false)
  bot.entity.position.x = .5
  bot.entities = {1:{position:east}}
  assert.equal(facilities.site(bot,east),false)
  bot.entities = {}
  const read = bot.blockAt
  bot.blockAt = p => p.equals(new Vec3(2,63,0)) ? null : read(p)
  assert.equal(facilities.site(bot,east),false)
})
test('a sloping site needs two other ways out',()=>{
  const bot=stationField(), east=new Vec3(1,64,0), read=bot.blockAt
  const pits=cells=>p=>cells.some(([x,z])=>p.x===x&&p.z===z&&p.y>=61) ? Object.assign(defaultBlock('air'),{position:p}) : read(p)
  bot.blockAt=pits([[2,0],[-1,0]])
  assert.equal(facilities.site(bot,east),true)
  assert.equal(facilities.site(bot,east,true),false)
  bot.blockAt=pits([[2,0],[-1,0],[0,1]])
  assert.equal(facilities.site(bot,east),false)
})
test('one-block alcove accepts a table but preserves the other exit', () => {
  const bot = stationField()
  const base = new Vec3(-67,59,184), west = base.offset(-1,0,0)
  bot.entity.position = new Vec3(-66.619,59,184.3)
  const south = base.offset(0,0,1)
  const air = [base,base.offset(0,1,0),south,south.offset(0,1,0),west]
  bot.blockAt = p => Object.assign(defaultBlock(air.some(q=>q.equals(p)) ? 'air' : p.y<59?'stone':'dirt'),{position:p})
  assert.equal(facilities.site(bot,west),true)
  assert.equal(facilities.site(bot,south),false)
  assert.deepEqual(facilities.stations(bot).spot,[-68,59,184])
  bot.entity.position.x=-66.95
  assert.equal(facilities.site(bot,west),false)
})
test('remembered stations require live confirmation and an unobstructed view', () => {
  const bot = stationField()
  const hints = [{position:[1,64,0],site_id:'home'}]
  assert.equal(facilities.stations(bot,hints).stations[0].present,false)
  const read = bot.blockAt
  const block = {name:'crafting_table',position:new Vec3(1,64,0)}
  bot.blockAt = p => block.position.equals(p) ? block : read(p)
  bot.world = {raycast:()=>null}
  const blocked = facilities.stations(bot,hints)
  assert.equal(blocked.table.reachable,false)
  assert.equal(blocked.spot,null)
  bot.world.raycast = () => block
  assert.deepEqual(facilities.stations(bot,hints).table,{...hints[0],present:true,reachable:true})
})
test('night stops table placement before equip', async () => {
  const bot = stationField()
  bot.time = {isDay:false}
  await assert.rejects(facilities.place(bot,{position:[1,64,0]},new AbortController().signal),
    /daylight-required/)
})

test('long sweep keeps a distant jungle beyond nearby foliage and stops at unloaded terrain', () => {
  const bot = {entity:{position:new Vec3(.5,63,.5),yaw:0}}
  for (const loaded of [true,false]) {
    bot.blockAt = p => {
      if (!loaded && p.z < -32) return null
      if (p.x < -1 && p.z === -4) return {name:'oak_leaves'}
      if (p.z === -49 && p.y >= 65) return {name:'jungle_leaves'}
      if (p.z === -69) return {name:'oak_log'}
      return {name:'air'}
    }
    const view = vision(bot,64)
    assert.equal(view.hits.some(h=>h.name==='jungle_leaves'),loaded)
    assert.equal(view.hits.some(h=>h.name==='oak_log'),false)
    assert.equal(view.incomplete,!loaded)
  }
})
test('overhead cut requires a clear drop, safe footing, foliage and live aim', async () => {
  for (const hazard of ['gap','leaf','gravel','wall','night',null]) {
    const bot = oakBot()
    const target = new Vec3(-219,67,162)
    const plan = {...oakPlan,target:[-219,67,162],overhead:true,daylightOnly:true}
    bot.time.isDay = hazard !== 'night'
    bot.blockAt = p => {
      const name = p.equals(target) && !bot.digs ? 'oak_log' :
        p.equals(target.offset(0,1,0)) ? (hazard==='gravel'?'gravel':'oak_leaves') :
        hazard==='leaf' && p.y===65 ? 'oak_leaves' :
        p.y===62 && hazard!=='gap' ? 'sand' : 'air'
      return Object.assign(defaultBlock(name),{position:p})
    }
    bot.world = {raycast:()=>hazard==='wall'?null:bot.blockAt(target)}
    bot.blockAtCursor = () => bot.blockAt(target)
    bot.dig = async () => { bot.digs++; bot.inventory.items=()=>[{name:'oak_log',count:1}] }
    const result = harvest(bot,plan,new AbortController().signal)
    if (hazard) await assert.rejects(result,/unsafe-target|daylight-required/)
    else assert.equal(await result,'direct')
    assert.equal(bot.digs,hazard?0:1)
  }
})
test('a single jungle trunk uses species-specific inventory confirmation', async () => {
  const bot=oakBot()
  const read=bot.blockAt
  bot.blockAt=p=>{
    const b=read(p)
    if (b.name==='oak_log') b.name='jungle_log'
    return b
  }
  const dig=bot.dig
  bot.dig=async b=>{await dig(b);bot.inventory.items=()=>[{name:'jungle_log',count:1}]}
  assert.equal(await harvest(bot,{...oakPlan,item:'jungle_log'},new AbortController().signal),'direct')
})

test('connection diagnostics exclude tokens, URLs, messages and unknown codes', () => {
  const {clientFault} = require('./bridge.cjs')
  const e = {code:'private',message:'private',response:{data:'private'}}
  assert.deepEqual(clientFault(e,'action'),{failure:'client-error',stage:'action',kind:'unknown'})
  e.cause = {code:'ECONNRESET'}
  assert.equal(clientFault(e,'before-login').kind,'ECONNRESET')
  e.response.status = 429
  assert.equal(clientFault(e,'before-login').kind,'http-429')
})

const {landscape} = require('./scouting.cjs')
test('biomes use loaded samples only and report reversible ledges', () => {
  const bot=ledge(1,0,true)
  const read=bot.blockAt
  bot.blockAt=p=>{
    if (p.z>10) return null
    const b=read(p)
    b.biome={name:p.x<0?'jungle':'desert'}
    return b
  }
  const result=landscape(bot)
  assert.equal(result.biome,'desert')
  assert.ok(result.samples.some(s=>s.name==='jungle'))
  assert.ok(result.samples.every(s=>s.z<=10))
  assert.deepEqual(result.ledges,[[16,64,-2]])
  const before=bot.blockAt
  bot.blockAt=p=>p.y===65 ? defaultBlock('stone') : before(p)
  assert.deepEqual(landscape(bot).ledges,[])
})

function remnantBot() {
  const bot=oakBot()
  const base=new Vec3(-219,63,163)
  const top=base.offset(0,4,0)
  const removed=[]
  bot.entity.yaw=Math.PI
  bot.blockAt=p=>{
    const name = p.y<63 ? 'rooted_dirt' :
      (p.equals(base)||p.equals(top)) && !removed.some(q=>q.equals(p)) ? 'oak_log' :
      p.equals(top.offset(1,0,0)) ? 'azalea_leaves' : 'air'
    return Object.assign(defaultBlock(name),{position:p})
  }
  bot.world={raycast:()=>bot.blockAt(top)}
  bot.blockAtCursor=()=>bot.blockAt(removed.length ? top : base)
  bot.dig=async b=>{
    assert.equal(b.name,'oak_log')
    removed.push(b.position)
    bot.inventory.items=()=>[{name:'oak_log',count:removed.length}]
    bot.digs++
  }
  return {bot,base,top}
}

test('Mint stump and crown require two independent cuts and two pickups',async ()=>{
  const {bot,base,top}=remnantBot()
  const signal=new AbortController().signal
  const scan=resources(bot,true)
  assert.equal(scan.logs[0].remnant,true)
  assert.deepEqual(scan.overhead,[])
  const plan={...oakPlan,daylightOnly:true,expectedStock:{},target:[-219,63,163],remnant:true}
  assert.equal(await harvest(bot,plan,signal),'direct')
  assert.equal(bot.inventory.items()[0].count,1)
  assert.equal(bot.blockAt(top).name,'oak_log')
  bot.entity.position=base.offset(.5,0,.5)
  const next=resources(bot,true)
  assert.deepEqual(next.overhead,[{name:'oak_log',position:[-219,67,163]}])
  const branch={...oakPlan,daylightOnly:true,expectedStock:{oak_log:1},target:[-219,67,163],
    before:1,overhead:true,approach:[-219,163]}
  assert.equal(await harvest(bot,branch,signal),'direct')
  assert.equal(bot.digs,2)
  assert.equal(bot.inventory.items()[0].count,2)
})

test('a stump on a slope continues below the player and its leaves may sit further out',()=>{
  const {remnant}=require('./wood.cjs')
  const {bot,base,top}=remnantBot()
  const read=bot.blockAt
  const world=changes=>p=>{
    const hit=changes.find(([x,y,z])=>p.equals(base.offset(x,y,z)))
    return hit ? defaultBlock(hit[3]) : read(p)
  }
  bot.blockAt=world([[0,-1,0,'oak_log'],[1,4,0,'air'],[2,5,0,'azalea_leaves'],[-1,0,0,'grass_block'],[0,0,1,'short_grass']])
  assert.equal(remnant(bot,base,'oak_log'),true)
  bot.blockAt=world([[0,-1,0,'oak_log'],[0,-2,0,'cobblestone']])
  assert.equal(remnant(bot,base,'oak_log'),false,'a post on a foundation is not a tree')
  bot.blockAt=world([[1,4,0,'oak_planks']])
  assert.equal(remnant(bot,base,'oak_log'),false,'building material beside the crown')
  assert.ok(top)
})

test('only a table this player placed can be picked up, in daylight and with an empty hand',async()=>{
  const bot=stationField(), at=new Vec3(1,64,0), read=bot.blockAt
  bot.blockAt=p=>p.equals(at) ? Object.assign(defaultBlock('crafting_table'),{position:p}) : read(p)
  bot.dig=async()=>{throw Error('must not dig')}
  bot.time={isDay:true}
  const plan={position:[1,64,0],before:{},after:{crafting_table:1},minimumHealth:20}
  await assert.rejects(facilities.reclaim(bot,plan,new AbortController().signal,()=>true),/station-changed/)
  bot.time={isDay:false}
  await assert.rejects(facilities.reclaim(bot,plan,new AbortController().signal,()=>true),/daylight-required/)
})

test('unconfirmed support, missing crown and unsafe clearance stop a stump cut',async ()=>{
  for (const [dx,dy,name] of [[0,-1,'air'],[0,4,'air'],[0,1,'sand'],[1,0,'water'],[1,4,'air']]) {
    const {bot,base}=remnantBot()
    const read=bot.blockAt
    bot.blockAt=p=>p.equals(base.offset(dx,dy,0)) ? defaultBlock(name) : read(p)
    const plan={...oakPlan,daylightOnly:true,expectedStock:{},target:[-219,63,163],remnant:true}
    await assert.rejects(harvest(bot,plan,new AbortController().signal),/unsafe-target/)
    assert.equal(bot.digs,0)
  }
})

test('a blocked angled ray permits inspection only, never a blind cut',()=>{
  const {bot,base,top}=remnantBot()
  const read=bot.blockAt
  bot.blockAt=p=>p.equals(base) ? defaultBlock('air') : read(p)
  bot.world.raycast=()=>null
  const side=resources(bot,true)
  assert.deepEqual(side.columns,[{name:'oak_log',position:[-219,67,163]}])
  assert.deepEqual(side.overhead,[])
  bot.entity.position=base.offset(.5,0,.5)
  const blocked=resources(bot,true)
  assert.deepEqual(blocked.columns,[])
  assert.deepEqual(blocked.overhead,[])
  bot.world.raycast=()=>read(top)
  assert.deepEqual(resources(bot,true).overhead,side.columns)
})

test('live biome registry order resolves unnamed blocks and skips unloaded chunks',()=>{
  const {bot}=remnantBot()
  const {trackBiomes,landscape}=require('./scouting.cjs')
  bot._client=new (require('node:events').EventEmitter)()
  trackBiomes(bot)
  bot._client.emit('registry_data',{id:'minecraft:worldgen/biome',
    entries:[{key:'minecraft:jungle'},{key:'minecraft:desert'}]})
  bot.world.getBiome=p=>p.x< -220 ? 0 : 1
  const read=bot.blockAt
  bot.blockAt=p=>p.x< -240 ? null : read(p)
  const info=landscape(bot)
  assert.equal(info.biome,'desert')
  assert.ok(info.samples.some(p=>p.name==='jungle'))
  assert.ok(info.samples.every(p=>p.x>= -240))
})

test('real world ray reaches the four-block crown from the Mint floor',()=>{
  const {bot,base,top}=remnantBot()
  const read=bot.blockAt
  bot.entity.position=base.offset(.5,0,.5)
  bot.blockAt=p=>p.equals(base) ? defaultBlock('air') : read(p)
  const World=require('prismarine-world')('1.21.1')
  const world=new World(null).sync
  world.getBlock=p=>{
    const position=p.floored()
    return {position,shapes:position.equals(top)?[[0,0,0,1,1,1]]:[]}
  }
  bot.world=world
  assert.ok(require('./wood.cjs').overhead(bot,top,'oak_log'))
})

test('vanilla stone accepts a wooden pickaxe and rejects the last use and modified tools',async()=>{
  const data=require('minecraft-data')('1.21.1')
  const Item=require('prismarine-item')('1.21.1')
  const Block=require('prismarine-block')('1.21.1')
  const mining=require('./mining.cjs')
  const pick=new Item(data.itemsByName.wooden_pickaxe.id,1)
  pick.slot=12
  const bot={time:{isDay:true},inventory:{items:()=>[pick],slots:{12:pick}},
    equip:async item=>{bot.heldItem=item}}
  const plan={tool:mining.tools(bot)[0],daylightOnly:true,expectedStock:{wooden_pickaxe:1}}
  assert.equal(plan.tool.remaining,59)
  await mining.equip(bot,plan,new AbortController().signal)
  mining.checkTool(bot,plan,Block.fromStateId(data.blocksByName.stone.defaultState))
  pick.durabilityUsed=58
  assert.equal(mining.tools(bot)[0].remaining,1)
  await assert.rejects(mining.equip(bot,plan,new AbortController().signal),/tool-changed/)
  pick.componentMap.set('enchantments',{data:[{}]})
  assert.deepEqual(mining.tools(bot),[])
})

test('stone floor mining keeps support and refuses a missing return ledge',()=>{
  const {safeGround}=require('./ground.cjs')
  const bot=oakBot()
  bot.entity.position.set(.5,64,.5)
  const p=new Vec3(1,63,0)
  bot.blockAt=q=>defaultBlock(q.y<64?'stone':'air')
  const ok=()=>safeGround(bot,p,false,bot.entity.position,'stone')
  assert.equal(ok(),true)
  assert.equal(safeGround(bot,p),false)
  for (const pos of [p.offset(0,-1,0),new Vec3(-1,63,0),new Vec3(0,63,0)]) {
    bot.blockAt=q=>defaultBlock(q.y<64 && !q.equals(pos)?'stone':'air')
    assert.equal(ok(),false)
  }
})

test('adjacent stone face is visible below a dirt overhang at Adam position',()=>{
  const {Vec3}=require('vec3')
  const World=require('prismarine-world')('1.21.1')
  const world=new World(null).sync
  const target=new Vec3(-68,59,184)
  const dirt=target.offset(0,1,0)
  world.getBlock=p=>{
    const position=p.floored()
    return {position,shapes:position.equals(target)||position.equals(dirt)?[[0,0,0,1,1,1]]:[]}
  }
  const bot={world,entity:{position:new Vec3(-66.619,59,184.3),eyeHeight:1.62}}
  const eye=bot.entity.position.offset(0,1.62,0)
  assert.ok(world.raycast(eye,target.offset(.5,.5,.5).minus(eye).normalize(),4).position.equals(dirt))
  const aim=require('./mining.cjs').sideAim(bot,target)
  assert.ok(aim.point)
  assert.ok(world.raycast(eye,aim.point.minus(eye).normalize(),4).position.equals(target))
})

test('a trunk is seen whole from beside it, but never through a wall', () => {
  const WorldSync = require('prismarine-world/src/worldsync')
  const {resources} = require('./resources.cjs')
  const look = (wall,cut) => {
    const bot = field('grass_block')
    bot.entity.position.set(18.5,63,3.5)
    bot.entity.eyeHeight = 1.62
    bot.time = {isDay:true}
    const read = bot.blockAt
    bot.blockAt = p => {
      const {x,y,z} = p.floored()
      const trunk = x === 18 && z === (wall ? 1 : 2) && y >= 63 && y <= 67 && !(cut && y === 64)
      const name = trunk ? 'oak_log' : wall && z === 2 && y >= 63 && y <= 70 ? 'stone' : null
      if (!name) return read(p)
      const block = defaultBlock(name)
      block.position = p.floored()
      return block
    }
    bot.world = {getBlock:bot.blockAt,raycast:WorldSync.prototype.raycast}
    bot.entity.yaw = Math.PI // Facing away: only the direct look can find the trunk.
    return resources(bot,true).vision.hits.filter(h => h.name === 'oak_log').map(h => h.position[1])
  }
  assert.deepEqual(look(false,false).sort(),[63,64,65])
  assert.deepEqual(look(false,true).sort(),[63,65])
  assert.deepEqual(look(true,false),[])
})
