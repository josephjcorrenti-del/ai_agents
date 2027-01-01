const test = require('node:test'), assert = require('node:assert')
const {Vec3} = require('vec3'), registry = require('prismarine-registry')('1.21.1'), Block = require('prismarine-block')(registry)
const {Physics,PlayerState} = require('prismarine-physics')
const {swim,afloat} = require('./swim.cjs')

// One row of water, a block deep, from the sea in the west to a beach in the east. `own` is what grows where he stands.
function shallow(own) {
  const name = (x,y) => y > 62 ? 'air' : y < 62 || x > 121 ? 'sand' : x === 120 ? own : x === 118 ? 'seagrass' : 'water'
  const blockAt = p => {
    const at = p.floored(), kind = registry.blocksByName[name(at.x,at.y)], block = Block.fromStateId(kind.name === 'water' ? kind.minStateId : kind.defaultState,0)
    block.position = at
    return block
  }
  const world = {getBlock:blockAt}, physics = Physics(registry,world)
  const controls = {forward:false,back:false,left:false,right:false,jump:true,sprint:false,sneak:false}
  const bot = {registry,version:'1.21.1',health:20,jumpTicks:0,jumpQueued:false,fireworkRocketDuration:0,inventory:{slots:[]},blockAt,world,
    entity:{position:new Vec3(120.008,62.098,-812.463),velocity:new Vec3(0,0,0),onGround:false,isInWater:false,isInLava:false,isInWeb:false,yaw:0,pitch:0,effects:{},attributes:{}},
    setControlState:(key,on) => { controls[key] = on }, clearControlStates:() => { for (const key in controls) controls[key] = false },
    look:async (yaw,pitch) => { bot.entity.yaw = yaw; bot.entity.pitch = pitch },
    waitForTicks:async n => { for (let i=0;i<n;i++) physics.simulatePlayer(new PlayerState(bot,controls),world).apply(bot) }}
  return bot
}

for (const own of ['water','seagrass','kelp']) test('he gets ashore from shallow water where '+own+' is', async () => {
  const bot = shallow(own), always = []
  for (let n=0;n<40;n++) { await bot.waitForTicks(1); always.push(afloat(bot)) }
  assert.ok(always.every(Boolean))
  await swim(bot,{ashore:true},new AbortController().signal)
  assert.ok(bot.entity.onGround && bot.entity.position.y === 63 && bot.entity.position.x > 122)
})
