'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {Vec3} = require('vec3')
const {plan} = require('./descend.cjs')
const Block = require('prismarine-block')('1.21.1')
const data = require('minecraft-data')('1.21.1')

// Level ground with the feet at 64. `cell` puts something else in a place.
function setup(cell, y=68, health=20) {
  const blockAt = p => {
    const {x,y:h,z} = p.floored(), [name,properties] = [cell(x,h,z) ?? (h < 64 ? 'stone' : 'air')].flat()
    const b = properties ? Block.fromProperties(data.blocksByName[name].id,{distance:1,waterlogged:false,...properties},0) : Block.fromStateId(data.blocksByName[name].defaultState,0)
    b.position = new Vec3(x,h,z)
    return b
  }
  return {health,blockAt,entity:{position:new Vec3(.5,y,.5),onGround:true}}
}
const leaf = ['oak_leaves',{persistent:false}]
const crown = (top=67, deep=1, what=leaf) => (x,y,z) => Math.max(Math.abs(x),Math.abs(z)) <= 2 && y <= top && y > top-deep ? what : null

test('nothing to do on the ground', () => assert.equal(plan(setup(() => null,64)),null))
test('he cuts the leaf under his feet when the ground is close', () => {
  const way = plan(setup(crown()))
  assert.deepEqual([way.steps.length,way.cuts.map(String),way.end.y,way.hurt],[0,['(0, 67, 0)'],64,1])
})
test('a thick crown is cut layer by layer', () => {
  const way = plan(setup(crown(69,3),70))
  assert.deepEqual([way.cuts.length,way.end.y,way.hurt],[3,64,1])
})
test('he takes no fall that is too deep, or that he has no health for', () => {
  assert.equal(plan(setup(crown(70),71)),undefined)
  assert.equal(plan(setup(crown(),68,10)),undefined)
  assert.ok(plan(setup(crown(66),67,10)))
})
test('he walks to a place where the ground comes nearer, instead of a fall that hurts', () => {
  const way = plan(setup((x,y,z) => x >= 2 && y === 64 ? 'stone' : crown()(x,y,z)))
  assert.deepEqual([way.steps.length,way.hurt],[2,0])
})
test('he steps off where the crown reaches down to the ground', () => {
  const way = plan(setup((x,y,z) => x >= 3 && y <= 66 ? 'stone' : crown()(x,y,z)))
  assert.deepEqual([way.cuts.length,way.hurt],[0,0])
})
test('leaves that somebody placed stay, and so does the trunk', () => {
  assert.equal(plan(setup(crown(67,1,['oak_leaves',{persistent:true}]))),undefined)
  const way = plan(setup((x,y,z) => x === 0 && z === 0 && y >= 64 && y < 67 ? 'oak_log' : crown()(x,y,z)))
  assert.equal(way.steps.length,1)
})
test('not into water, lava or a hole', () => {
  for (const name of ['water','lava','magma_block']) assert.equal(plan(setup((x,y,z) => y === 63 ? name : crown()(x,y,z))),undefined)
  assert.equal(plan(setup((x,y,z) => Math.max(Math.abs(x),Math.abs(z)) === 2 && y < 67 ? 'stone' : crown()(x,y,z))),undefined)
})
