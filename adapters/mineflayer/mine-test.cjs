'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {Vec3} = require('vec3')
const {brackets,soft,spade,objection,around,open,tread,delve,shed} = require('./mine.cjs')
const empty = n => ['air','water','lava','wall_torch'].includes(n)
// A tunnel two blocks high from x 0 to 4 in solid stone.
function world(changed={}) {
  const base = {}
  for (let x=0;x<5;x++) for (const y of [10,11]) base[`${x},${y},0`] = 'air'
  const names = {...base,...changed}
  const blockAt = p => {
    const name = names[p.toArray().join()] ?? 'stone'
    if (name === 'unloaded') return null
    return {name,position:p,boundingBox:empty(name) ? 'empty' : 'block',shapes:empty(name) ? [] : [[0,0,0,1,1,1]]}
  }
  return {blockAt,entity:{position:new Vec3(4.5,10,.5),onGround:true},game:{dimension:'overworld',gameMode:'survival'},
    inventory:{items:() => [],emptySlotCount:() => 5}}
}
const judge = (changed,at=[5,10,0]) => { const bot = world(changed); return objection(bot,new Vec3(...at),around(bot)) }

test('rock goes only when nothing dangerous lies behind it', () => {
  assert.equal(judge({}),null)
  for (const [at,name,why] of [['6,10,0','lava','lava'],['5,10,1','water','water'],['5,9,0','lava','lava'],['6,10,0','air','cave'],
    ['5,11,0','gravel','falls'],['5,10,0','oak_planks','strange'],['5,10,0','chest','strange'],['5,10,-1','unloaded','unknown'],['6,10,0','magma_block','hazard']])
    assert.equal(judge({[at]:name}),why,name)
})
test('a floor someone can walk on stays', () => {
  assert.equal(judge({'5,11,0':'air','5,12,0':'air'}),'floor')
  assert.equal(judge({},[2,9,0]),'floor')
})
test('the way includes stairs that can be climbed back, but no holes and no water', () => {
  const steps = {}
  for (let n=1;n<4;n++) for (let h=0;h<4;h++) steps[`${4+n},${10-n+h},0`] = 'air'
  const reached = open(world(steps)).map(p => p.toArray().join())
  assert(reached.includes('7,7,0') && reached.includes('0,10,0'))
  assert(!open(world({'5,10,0':'air','5,11,0':'air','5,9,0':'air','5,8,0':'air'})).some(p => p.x === 5))
  assert(!open(world({'5,10,0':'water','5,11,0':'air'})).some(p => p.x === 5))
})
test('bad plans are refused before he moves', async () => {
  const bot = world(), signal = new AbortController().signal
  for (const path of [[[4,10,0]],[[4,10,0],[2,10,0]],[[4,10,0],[5,12,0]],null]) await assert.rejects(tread(bot,{path},signal),/invalid-command/)
  await assert.rejects(tread(bot,{path:[[0,10,0],[1,10,0]]},signal),/start-mismatch/)
  for (const plan of [{},{cells:[[5,10,0]],ores:[[5,11,0]]},{cells:Array(5).fill([5,10,0])}]) await assert.rejects(delve(bot,plan,signal),/invalid-command/)
  await assert.rejects(shed(bot,{items:{raw_iron:3}},signal),/invalid-command/)
})
test('a torch goes on the side wall, never first on the rock that is dug next', () => {
  // The tunnel runs east, and the rock ahead of x 4 goes next.
  const faces = brackets(world(),new Vec3(4,10,0)).map(([,f]) => f.toArray().join())
  assert.deepEqual(new Set(faces.slice(0,2)),new Set(['0,0,1','0,0,-1']))
  assert.deepEqual(faces.slice(2),['0,1,0','-1,0,0'])
  assert(!brackets(world({'4,11,1':'iron_ore'}),new Vec3(4,10,0)).some(([,f]) => f.toArray().join() === '0,0,-1'))
})
test('soft ground is dug with a shovel or by hand, never with a pickaxe', async () => {
  const bag = (...names) => names.map(([name,maxDurability],slot) => ({name,maxDurability,durabilityUsed:0,slot}))
  const held = async (items,heldItem=items[0]) => {
    const bot = {inventory:{items:() => items},heldItem,equip:async i => { bot.heldItem = i },unequip:async () => { bot.heldItem = null }}
    await spade(bot)
    return bot.heldItem?.name
  }
  const pick = ['diamond_pickaxe',1561]
  assert.equal(await held(bag(pick,['iron_shovel',250],['stone_shovel',131],['torch'])),'stone_shovel')
  assert.equal(await held(bag(pick,['torch'])),'torch')
  assert.equal(await held(bag(pick)),undefined)
  assert(soft({material:'mineable/shovel'}) && !soft({material:'mineable/pickaxe'}))
})
