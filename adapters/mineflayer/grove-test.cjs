'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {Vec3} = require('vec3')
const {room,grown} = require('./grove.cjs')
const {evening,storm} = require('./shelter.cjs')
const world = changed => ({blockAt:p => {
  const name = changed[p.toArray().join()] ?? (p.y < 64 ? 'grass_block' : 'air')
  return {name,position:p,boundingBox:name === 'air' || name.endsWith('_sapling') ? 'empty' : 'block',shapes:name === 'air' ? [] : [[0,0,0,1,1,1]]}
}})

test('a tree gets natural ground, free sky and distance from everything built or grown', () => {
  const at = new Vec3(0,64,0)
  assert.equal(room(world({}),at),true)
  for (const [place,name] of [['0,63,0','farmland'],['2,63,2','farmland'],['0,70,0','oak_leaves'],['2,64,0','chest'],['-2,64,1','oak_log'],
    ['2,64,2','oak_sapling'],['1,63,0','water'],['1,63,1','oak_planks']]) assert.equal(room(world({[place]:name}),at),false,name)
  assert.equal(room(world({'4,64,0':'oak_sapling','3,64,3':'oak_log','3,66,0':'oak_leaves'}),at),true)
})
test('a thunderstorm counts as evening, rain alone does not', () => {
  const bot = {time:{timeOfDay:1000},isRaining:true,thunderState:0}
  assert.equal(evening(bot),false)
  bot.thunderState = 1
  assert.equal(storm(bot) && evening(bot),true)
  bot.isRaining = false
  assert.equal(evening(bot),false)
  bot.time.timeOfDay = 12000
  assert.equal(evening(bot),true)
})
test('only a tree that grew by itself is cut, never something built', () => {
  const tree = (extra={},persistent='false') => {
    const names = {...Object.fromEntries([0,1,2,3,4].map(y => [`0,${64+y},0`,'spruce_log'])),'1,67,0':'spruce_leaves',...extra}, plain = world(names)
    return {blockAt:p => ({...plain.blockAt(p),getProperties:() => ({persistent})})}
  }
  const at = new Vec3(0,64,0)
  assert.equal(grown(tree(),at),true)
  assert.equal(grown(tree({},'true'),at),false)
  assert.equal(grown(tree({'1,64,0':'spruce_log'}),at),false)
  assert.equal(grown(tree({'0,63,0':'oak_planks'}),at),false)
  assert.equal(grown(tree({'1,67,0':'air'}),at),false)
})
