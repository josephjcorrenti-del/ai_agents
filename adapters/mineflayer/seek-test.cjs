'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {Vec3} = require('vec3')
const {seek} = require('./seek.cjs')
const Block = require('prismarine-block')('1.21.1')
const data = require('minecraft-data')('1.21.1')
const WorldSync = require('prismarine-world/src/worldsync')

function setup(change) {
  const getBlock = p => {
    const {x,y,z} = p.floored(), name = change[[x,y,z].join()] ?? (y > 63 ? 'air' : 'stone')
    const b = Block.fromStateId(data.blocksByName[name].defaultState,0)
    b.position = new Vec3(x,y,z)
    return b
  }
  return {blockAt:getBlock,world:{getBlock,raycast:WorldSync.prototype.raycast},entity:{position:new Vec3(.5,64,.5),eyeHeight:1.62}}
}
test('finds exposed sand in sight, nearest first', () => {
  assert.deepEqual(seek(setup({'20,63,3':'sand','8,63,2':'sand'}),'sand'),[[8,63,2],[20,63,3]])
})
test('ignores buried, hidden, submerged and unsupported sand', () => {
  assert.deepEqual(seek(setup({'8,62,2':'sand'}),'sand'),[])
  const wall = Object.fromEntries([64,65,66].flatMap(y => [-1,0,1,2].map(z => [`4,${y},${z}`,'stone'])))
  assert.deepEqual(seek(setup({'8,63,0':'sand',...wall}),'sand'),[])
  assert.deepEqual(seek(setup({'8,63,2':'sand','8,64,2':'water'}),'sand'),[])
  assert.deepEqual(seek(setup({'8,63,2':'sand','8,62,2':'air'}),'sand'),[])
  assert.deepEqual(seek(setup({'8,63,2':'sand','9,63,2':'water'}),'sand'),[])
})
test('only loose material can be sought', () => {
  for (const item of ['stone','oak_log','diamond_ore']) assert.throws(() => seek(setup({}),item),/invalid-command/)
})
