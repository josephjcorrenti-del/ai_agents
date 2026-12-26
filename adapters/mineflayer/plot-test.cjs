'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {Vec3} = require('vec3')
const {level, lay} = require('./plot.cjs')
const world = changed => ({game:{dimension:'overworld',gameMode:'survival'},entity:{position:new Vec3(1.5,64,.5),onGround:true},inventory:{items:() => []},blockAt:p => {
  const name = changed[p.toArray().join()] ?? (p.y < 64 ? 'grass_block' : 'air')
  return {name,position:p,boundingBox:['air','short_grass'].includes(name) ? 'empty' : 'block',shapes:['air','short_grass'].includes(name) ? [] : [[0,0,0,1,1,1]]}
}})

test('a new field needs level natural ground with nothing on it', () => {
  const at = new Vec3(0,64,0)
  assert.equal(level(world({}),at),true)
  assert.equal(level(world({'2,64,1':'short_grass'}),at),true)
  for (const [place,name] of [['3,63,0','farmland'],['0,63,0','air'],['1,63,1','oak_planks'],['-3,64,3','oak_sapling'],['2,64,0','chest'],['0,62,0','air'],['0,67,0','oak_leaves'],['1,63,0','water']])
    assert.equal(level(world({[place]:name}),at),false,name)
})
test('steps that are unknown or lack their tool are refused', async () => {
  const signal = new AbortController().signal, bot = world({})
  await assert.rejects(lay(bot,{step:'flood',targets:[]},signal),/invalid-command/)
  await assert.rejects(lay(bot,{step:'pour',targets:[]},signal),/invalid-command/)
  for (const plan of [{step:'scoop'},{step:'pour',targets:[[0,64,0]]},{step:'till',targets:[[0,64,0]]}]) await assert.rejects(lay(bot,plan,signal),/harvest-precondition/)
})
