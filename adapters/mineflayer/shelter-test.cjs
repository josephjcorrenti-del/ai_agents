'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {Vec3} = require('vec3')
const {sealed, spots, burrow, evening} = require('./shelter.cjs')
const Block = require('prismarine-block')('1.21.1')
const data = require('minecraft-data')('1.21.1')

function setup(change={}, y=64) {
  const cells = new Map(Object.entries(change))
  const blockAt = p => {
    const {x,y,z} = p.floored(), name = cells.get([x,y,z].join()) ?? (y > 63 ? 'air' : y === 63 ? 'grass_block' : 'dirt')
    const b = Block.fromStateId(data.blocksByName[name].defaultState,0)
    b.position = new Vec3(x,y,z)
    return b
  }
  return {blockAt,entity:{position:new Vec3(.5,y,.5),onGround:true},game:{dimension:'overworld',gameMode:'survival'},
    inventory:{items:() => []},time:{timeOfDay:12000}}
}
const spot = bot => spots(bot).some(p => p.join() === '0,0')
test('solid soil can be dug, disturbed ground cannot', () => {
  assert.ok(spot(setup()))
  for (const [at,name] of [['0,61,0','water'],['1,62,0','air'],['0,60,0','lava'],['0,60,0','air'],['0,62,1','gravel'],['0,63,0','sand'],['-1,61,0','lava']]) {
    assert.ok(!spot(setup({[at]:name})),`${name} at ${at}`)
  }
  assert.ok(!spot(setup({'0,61,0':'stone'})),'stone needs a pickaxe')
})
test('only a completely closed hole counts as sealed', () => {
  const closed = {'0,61,0':'air','0,62,0':'air'}
  assert.ok(sealed(setup(closed,61)))
  assert.ok(!sealed(setup({...closed,'0,63,0':'air'},61)))
  assert.ok(!sealed(setup({...closed,'1,62,0':'air'},61)))
  assert.ok(!sealed(setup()))
})
test('unsafe ground is refused before anything is dug', async () => {
  const bot = setup({'0,61,0':'water'})
  bot.dig = () => assert.fail('dug')
  await assert.rejects(burrow(bot,new AbortController().signal),/shelter-blocked/)
})
test('evening is read from the world clock', () => {
  assert.ok(evening(setup()))
  assert.ok(!evening({time:{timeOfDay:6000}}))
  assert.ok(!evening({}))
})
