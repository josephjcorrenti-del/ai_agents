'use strict'
const test = require('node:test'), assert = require('node:assert')
const {Vec3} = require('vec3'), registry = require('prismarine-registry')('1.21.1'), Block = require('prismarine-block')(registry)
const {Physics,PlayerState} = require('prismarine-physics')
const {pass} = require(process.env.DOOR ?? './door.cjs')

const kind = registry.blocksByName.oak_door
const state = want => {
  for (let id=kind.minStateId;id<=kind.maxStateId;id++) {
    const has = Block.fromStateId(id,0).getProperties()
    if (Object.entries(want).every(([k,v]) => String(has[k]) === String(v))) return id
  }
}
// A door at 0 64 0 in a wall, on a plain of stone. `way` is where he comes from.
function doorway(facing, hinge, way, aside, open) {
  const along = ['north','south'].includes(facing)
  const blockAt = p => {
    const at = p.floored(), wall = (along ? at.z : at.x) === 0
    const id = at.y < 64 ? registry.blocksByName.stone.defaultState : wall && at.x === 0 && at.z === 0 && at.y < 66 ? state({facing,hinge,open:bot.open,half:at.y === 64 ? 'lower' : 'upper',powered:false}) :
      wall && at.y < 68 ? registry.blocksByName.oak_planks.defaultState : 0
    return Object.assign(Block.fromStateId(id,0),{position:at})
  }
  const world = {getBlock:blockAt,raycast:() => ({position:new Vec3(0,64,0)})}, physics = Physics(registry,world)
  const controls = {forward:false,back:false,left:false,right:false,jump:false,sprint:false,sneak:false}
  const bot = {registry,version:'1.21.1',health:20,jumpTicks:0,jumpQueued:false,fireworkRocketDuration:0,inventory:{slots:[]},blockAt,world,open,ticks:0,ducked:0,
    entity:{position:new Vec3(way[0]+.5+aside,64,way[1]+.5-aside),velocity:new Vec3(0,0,0),onGround:true,isInWater:false,isInLava:false,isInWeb:false,yaw:0,pitch:0,effects:{},attributes:{}},
    setControlState:(key,on) => { controls[key] = on }, clearControlStates:() => { for (const key in controls) controls[key] = false },
    look:async (yaw,pitch) => { bot.entity.yaw = yaw; bot.entity.pitch = pitch }, lookAt:async () => {}, activateBlock:async () => { bot.open = !bot.open },
    waitForTicks:async n => { for (let i=0;i<n;i++) { bot.ticks++; bot.ducked += controls.sneak; physics.simulatePlayer(new PlayerState(bot,controls),world).apply(bot) } }}
  return bot
}

test('he goes through a door of any kind without ducking, and closes it', async () => {
  let most = 0, ducked = 0, all = 0, usual = 0
  for (const facing of ['north','south','east','west']) for (const hinge of ['left','right']) for (const side of [1,-1]) for (const aside of [-.3,-.2,-.1,0,.1,.2,.3]) for (const open of [false,true]) {
    const way = ['north','south'].includes(facing) ? [0,side] : [side,0], bot = doorway(facing,hinge,way,aside,open)
    const {side:end,closed} = await pass(bot,{door:[0,64,0]},new AbortController().signal)
    const label = [facing,hinge,side,aside,open].join()
    assert.deepEqual(end.map(n => n+0),[0-way[0],64,0-way[1]].map(n => n+0),label)
    assert.equal(closed,!open,label)
    const {x,y,z} = bot.entity.position
    assert.ok(y === 64 && Math.hypot(x-.5+way[0],z-.5+way[1]) < .25,label+' '+bot.entity.position)
    most = Math.max(most,bot.ticks); ducked += bot.ducked; all += bot.ticks
    if (Math.abs(aside) <= .1) usual = Math.max(usual,bot.ducked)
  }
  if (process.env.DOOR) console.log({most,ducked,all,usual})
  // Only who stands far from the middle creeps there first, for a moment.
  assert.ok(ducked < all*.1,`${ducked} of ${all}`)
  assert.ok(usual <= 2,String(usual))
  assert.ok(most < 45,String(most))
})
