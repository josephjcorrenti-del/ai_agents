'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {EventEmitter} = require('node:events')
const {Vec3} = require('vec3')
const registry = require('minecraft-data')('1.21.1')
const {ground, atlas} = require('./atlas.cjs')
const {trim} = require('./trim.cjs')
const {smelt} = require('./smelt.cjs')
const {clear} = require('./elevation.cjs')
const {lane} = require('./glide.cjs')
const {crossing,cross,shore} = require('./swim.cjs')
const {ears} = require('./listen.cjs')
const leaves = ['oak_leaves',{persistent:false,waterlogged:false,distance:1}]
const Block = require('prismarine-block')('1.21.1')
const signal = new AbortController().signal

// A flat stone world with its feet level at 64. Changed blocks are given by position.
function world(changes={}, position=new Vec3(.5,64,.5)) {
  const blocks = {...changes}
  const blockAt = at => {
    const p = at.floored(), [name,properties={}] = [blocks[`${p.x},${p.y},${p.z}`] ?? (p.y < 64 ? 'stone' : 'air')].flat()
    const block = Block.fromProperties(registry.blocksByName[name].id,properties,0)
    block.position = p
    return block
  }
  const bot = {registry,health:20,dug:[],entity:{position,eyeHeight:1.62,onGround:true},blockAt,
    lookAt:async () => {},waitForTicks:async () => {},
    dig:async b => { bot.dug.push(b.position.toString()); blocks[`${b.position.x},${b.position.y},${b.position.z}`] = 'air' },
    world:{raycast(eye,way,range) {
      for (let d=0;d<=range;d+=.02) { const b = blockAt(eye.plus(way.scaled(d))); if (b.name !== 'air') return b }
      return null
    }}}
  return bot
}
const column = (bot,x) => ground(y => bot.blockAt(new Vec3(x,y,0)),64)

test('a column reports where the feet would be and what is there', () => {
  const bot = world({'1,64,0':'short_grass','2,63,0':'water','3,63,0':'lava','4,64,0':'stone','5,64,0':leaves,'6,64,0':['oak_fence',{north:false,south:false,east:false,west:false,waterlogged:false}]})
  assert.deepEqual(column(bot,0).slice(0,2),[64,'.'])
  assert.deepEqual(column(bot,1).slice(0,2),[64,'p'])
  assert.deepEqual(column(bot,2).slice(0,2),[63,'~'])
  assert.deepEqual(column(bot,3).slice(0,2),[63,'!'])
  assert.deepEqual(column(bot,4).slice(0,2),[65,'.'])
  assert.deepEqual(column(bot,5).slice(0,2),[64,'L'])
  assert.equal(column(bot,6)[1],'#')
})
test('near chunks are detailed, far ones coarse, and only the own one is sent again at once', () => {
  let now = 0
  const read = atlas(world({'6,64,0':'iron_ore','6,64,6':'stone','7,64,7':'iron_ore'}),() => now)
  const first = read()
  assert.equal(first.chunks.length,25)
  for (const {ring,step,heights,kinds} of first.chunks) {
    assert.equal(step,ring > 1 ? 4 : 1)
    assert.equal(heights.length,(16/step)**2)
    assert.equal(kinds.length,heights.length)
  }
  assert.ok(first.sights.some(s => s.name === 'iron_ore' && s.at.join() === '6,64,0'))
  assert.equal(read().chunks.length,1)
  now = 61000
  assert.equal(read().chunks.length,25)
})
test('ore hidden in rock is not reported', () => {
  assert.deepEqual(atlas(world({'5,60,0':'iron_ore'}))().sights,[])
})
test('natural leaves are cut, placed ones and other blocks are not', async () => {
  const bot = world({'1,64,0':leaves,'1,65,0':leaves})
  assert.deepEqual(await trim(bot,{to:[1,64,0]},signal),{cut:2,leaves:['oak_leaves']})
  for (const block of [['oak_leaves',{persistent:true,waterlogged:false,distance:1}],'stone','oak_planks']) {
    const other = world({'1,64,0':leaves,'1,65,0':block})
    await assert.rejects(trim(other,{to:[1,64,0]},signal),/unsafe-target/)
    assert.equal(other.dug.length,0)
  }
  await assert.rejects(trim(world(),{to:[2,64,0]},signal),/invalid-command/)
})
test('a crossing needs open water all the way and a sound bank', () => {
  const pond = {'1,63,0':'water','2,63,0':'water'}, start = new Vec3(0,64,0)
  // The landing is level with the start, one above the water.
  assert.equal(crossing(world(pond),start,[1,0],2,0),true)
  assert.equal(crossing(world({...pond,'2,64,0':'stone'}),start,[1,0],2,0),false)
  assert.equal(crossing(world({...pond,'3,63,0':'lava'}),start,[1,0],2,0),false)
  assert.equal(crossing(world({...pond,'1,61,0':'magma_block'}),start,[1,0],2,0),false)
  assert.equal(crossing(world(pond),start,[1,0],3,0),false)
})
test('a furnace someone else uses is left alone', async () => {
  const stock = [{name:'raw_iron',count:2},{name:'oak_planks',count:2}]
  const cases = [{inputItem:() => ({count:1})},{outputItem:() => ({count:1})},{lit:true}]
  for (const busy of cases) {
    const bot = world({'2,64,0':['furnace',{facing:'north',lit:!!busy.lit}]})
    bot.waitForTicks = async () => {}
    let closed = 0
    Object.assign(bot,{inventory:{items:() => stock,emptySlotCount:() => 9},closeWindow:async () => { closed++ },
      openFurnace:async () => ({inputItem:() => null,outputItem:() => null,fuelItem:() => ({type:1,count:1}),fuel:0,...busy,
        takeFuel:() => assert.fail('touched'),putFuel:() => assert.fail('touched'),putInput:() => assert.fail('touched')})})
    await assert.rejects(smelt(bot,{position:[2,64,0],product:'iron_ingot',input:'raw_iron',fuel:'oak_planks',quantity:2},signal),/furnace-busy/)
    assert.equal(closed,1)
  }
  for (const change of [{fuel:'raw_iron'},{input:'oak_log'},{product:'charcoal'},{product:'stick'},{quantity:9},{quantity:0}]) {
    await assert.rejects(smelt(world(),{position:[2,64,0],product:'iron_ingot',input:'raw_iron',fuel:'oak_planks',quantity:2,...change},signal),/invalid-command/)
  }
})
test('fuel lying in a cold furnace is put back, even when smelting fails', async () => {
  const bot = world({'2,64,0':['furnace',{facing:'north',lit:false}]}), stock = [{name:'raw_iron',count:2},{name:'oak_planks',count:2}]
  let fuel = {type:77,count:3}, closed = 0
  Object.assign(bot,{inventory:{items:() => stock,emptySlotCount:() => 9},closeWindow:async () => { closed++ },
    openFurnace:async () => ({inputItem:() => null,outputItem:() => null,fuelItem:() => fuel,fuel:0,
      takeFuel:async () => { fuel = null },putFuel:async (type,meta,count) => { fuel = {type,count} },
      putInput:async () => { throw Error('window-lost') }})})
  await assert.rejects(smelt(bot,{position:[2,64,0],product:'iron_ingot',input:'raw_iron',fuel:'oak_planks',quantity:2},signal))
  assert.equal(closed,1)
  assert.deepEqual(fuel,{type:77,count:3})
})
test('low ceilings, ice and drops are on the map', () => {
  const bot = world({'1,66,0':leaves,'2,66,0':'oak_log','3,63,0':'ice','4,67,0':leaves})
  assert.deepEqual([1,2,3,4].map(x => column(bot,x)[1]),['l','c','i','.'])
  const cliff = world({})
  const blockAt = cliff.blockAt
  cliff.blockAt = p => p.x >= 8 ? blockAt(new Vec3(p.x,200,p.z)) : blockAt(p)
  assert.deepEqual(column(cliff,9),[40,'v',null])
})
test('a step fits under leaves three blocks up, but not under two or under lava', () => {
  const low = new Vec3(0,64,0), high = new Vec3(1,65,0)
  const fits = (at,name) => clear(world({'1,64,0':'stone',[at]:name}),low,high,true)
  assert.equal(fits('0,67,0',leaves),true)
  assert.equal(fits('0,66,0',leaves),false)
  assert.equal(fits('0,67,0','lava'),false)
  assert.equal(fits('0,67,0','sand'),false)
})
test('leaves over the lower side of a step are cut', async () => {
  const bot = world({'1,64,0':'stone','0,66,0':leaves,'0,67,0':'stone'})
  assert.equal((await trim(bot,{to:[1,65,0]},signal)).cut,1)
})
test('ice is crossed only as far as nothing beside it is harmful or deep', () => {
  const ice = Object.fromEntries([0,1,2,3,4,5].map(x => [`${x},63,0`,'ice'])), way = [0,1,2,3,4,5].map(x => new Vec3(x,64,0))
  assert.equal(lane(world(ice),way),6)
  assert.equal(lane(world({...ice,'4,63,1':'lava'}),way),4)
  assert.equal(lane(world({...ice,'4,61,1':'magma_block'}),way),6) // Under solid ground.
  assert.equal(lane(world({...ice,'3,63,0':'water'}),way),3)
  assert.equal(lane(world({...ice,'3,65,0':'stone'}),way),3)
})
test('farmland and paths are ground, but nothing drops onto farmland', () => {
  const bot = world({'1,63,0':'farmland','1,64,0':'wheat','2,63,0':'dirt_path','3,63,0':'farmland','3,64,0':'stone'})
  assert.deepEqual([1,2,3].map(x => column(bot,x)[1]),['f','d','.'])
  const way = [new Vec3(0,65,0),new Vec3(1,64,0),new Vec3(2,64,0)]
  assert.equal(lane(world({'0,64,0':'stone','1,63,0':'farmland'}),way),1)
  assert.equal(lane(world({'0,64,0':'stone','1,63,0':'dirt_path'}),way),3)
})
test('nobody walks over the fruit in a field', () => {
  const bot = world({'1,64,0':'pumpkin','2,64,0':'melon','3,64,0':'hay_block'})
  assert.deepEqual([1,2,3].map(x => column(bot,x).slice(0,2)),[[65,'#'],[65,'#'],[65,'.']])
})
test('the small rise off farmland is refused under a low ceiling', () => {
  const field = {'0,63,0':'farmland','1,63,0':'spruce_log'}, way = [new Vec3(0,64,0),new Vec3(1,64,0)]
  assert.equal(lane(world(field),way),2)
  assert.equal(lane(world({...field,'1,66,0':'spruce_leaves'}),way),1)
  assert.equal(lane(world({...field,'0,66,0':'spruce_leaves','1,66,0':'spruce_leaves'}),way),2)
})
test('he climbs out where he can walk on, not onto a ledge', () => {
  const sea = {}
  for (let x=-20;x<=6;x++) for (let z=-20;z<=20;z++) for (const y of [63,62]) sea[`${x},${y},${z}`] = 'water'
  for (let x=7;x<=20;x++) for (let z=-20;z<=20;z++) if (z < 5) for (const y of [64,65]) sea[`${x},${y},${z}`] = 'stone'
  sea['6,63,0'] = 'stone'
  const bot = world(sea)
  bot.entity.position = new Vec3(.5,63.5,.5)
  const end = shore(bot).at(-1)
  assert.ok(end.x > 7 && end.z > 5,String(end))
})
test('he keeps away from the edge of a waterfall', async () => {
  const sea = {}
  for (let x=1;x<=9;x++) for (let z=-3;z<=3;z++) sea[`${x},63,${z}`] = 'water'
  await assert.rejects(cross(world({...sea,'2,63,3':'air'}),{to:[6,0]},signal),/no-water-route/)
  await assert.rejects(cross(world({...sea,'2,63,3':['water',{level:3}]}),{to:[6,0]},signal),/no-water-route/)
  const river = {'1,63,0':'water','2,63,0':'water'}
  assert.equal(crossing(world({...river,'1,63,1':'air'}),new Vec3(0,64,0),[1,0],2,0),false)
})
test('a wide look shows distant chunks coarsely', () => {
  const near = atlas(world())(), far = atlas(world())(5)
  assert.equal(near.chunks.length,25)
  assert.equal(far.chunks.length,121)
  assert.equal(Math.max(...far.chunks.map(c => c.ring)),5)
})
test('a leg over open water is refused past land, hazards, or too far', async () => {
  const sea = {}
  for (let x=1;x<=9;x++) for (let z=-3;z<=3;z++) sea[`${x},63,${z}`] = 'water'
  const go = (blocks,to) => cross(world({...sea,...blocks}),{to},signal)
  await assert.rejects(go({},[40,0]),/start-mismatch/) // He was teleported after the way was planned, so he looks around again.
  await assert.rejects(go({},[8,.5]),/invalid-command/)
  const wall = name => Object.fromEntries([-3,-2,-1,0,1,2,3].map(z => [`3,${name === 'stone' ? 63 : 61},${z}`,name]))
  await assert.rejects(go(wall('stone'),[8,0]),/no-water-route/)
  await assert.rejects(go(wall('magma_block'),[8,0]),/no-water-route/)
  await assert.rejects(cross(world(),{to:[3,0]},signal),/unstable-start/)
})
test('the planner may go on five times before the owner has to speak again', async () => {
  const bot = {_client:new EventEmitter(),players:{Boss:{username:'Boss',uuid:'id'}},entity:{position:new Vec3(0,64,0)}}
  const ear = ears(bot,'Boss')
  for (let round=0;round<2;round++) {
    for (let i=0;i<5;i++) {
      assert.equal(ear.renew(),true)
      for (let n=0;n<480;n++) ear.spend()
      assert.throws(() => ear.spend(),/invalid-command/)
    }
    assert.equal(ear.renew(),false)
    assert.throws(() => ear.spend(),/invalid-command/)
    for (let i=0;i<9;i++) assert.equal(ear.renew(true),true)
    for (let n=0;n<480;n++) ear.spend()
    assert.throws(() => ear.spend(),/invalid-command/)
    assert.equal(ear.renew(),false)
    bot._client.emit('playerChat',{sender:'id',plainMessage:'Adam, continue'})
    await ear.listen(0,signal)
  }
})
