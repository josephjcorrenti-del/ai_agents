'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {Vec3} = require('vec3')
const {ledge} = require('./swim.cjs')
const Block = require('prismarine-block')('1.21.1')
const data = require('minecraft-data')('1.21.1')

// A block of leaves high above the sea, unless `cell` says otherwise. The water reaches up to y 62.
function setup(cell=() => null, y=100) {
  const blockAt = p => {
    const {x,y:h,z} = p.floored(), name = cell(x,h,z) ?? (x === 0 && z === 0 && h === y-1 ? 'oak_leaves' : h > 62 ? 'air' : h > 59 ? 'water' : 'dirt')
    const b = Block.fromStateId(data.blocksByName[name].defaultState,0)
    b.position = new Vec3(x,h,z)
    return b
  }
  return {blockAt,entity:{position:new Vec3(.5,y,.5),onGround:true}}
}
const jumps = (...a) => ledge(setup(...a),[50,0])

test('he may jump from any height into open water', () => {
  for (const y of [66,100,250]) assert.equal(jumps(undefined,y)[2],62)
})
test('he walks over the leaves to the edge that lies nearest to his goal', () => {
  const [steps,over] = jumps((x,y,z) => y === 99 && Math.abs(x) <= 2 && Math.abs(z) <= 2 ? 'oak_leaves' : null)
  assert.equal(steps.length,2)
  assert.ok(Math.max(Math.abs(over.x),Math.abs(over.z)) === 3)
})
test('not into a gully, from which there is no way out', () => {
  const walls = (x,y,z) => y < 80 && Math.max(Math.abs(x),Math.abs(z)) > 4 ? 'stone' : null
  assert.equal(jumps(walls),null)
  // With a bank at the level of the water on one side, he gets out.
  assert.ok(jumps((x,y,z) => x > 4 ? y <= 62 ? 'grass_block' : null : walls(x,y,z)))
})
test('not onto anything on the way down, not into a current, a fire or onto dry land', () => {
  const under = name => (x,y,z) => y === 70 && Math.abs(x) <= 6 && Math.abs(z) <= 6 ? name : null
  assert.equal(jumps(under('oak_leaves')),null)
  assert.equal(jumps(under('lava')),null)
  assert.equal(jumps((x,y) => y === 62 ? 'dirt' : null),null)
  assert.equal(jumps((x,y) => y === 61 ? 'magma_block' : null),null)
})
test('down a stepped crown and through the vines on it, but no step that would hurt', () => {
  // Leaves two blocks further down all around, with vines beside them, as on the oaks in a swamp.
  const crown = deep => (x,y,z) => { const n = Math.max(Math.abs(x),Math.abs(z)); return n <= 2 && y === 99-deep ? 'oak_leaves' : n === 3 && y < 100-deep && y > 62 ? 'vine' : null }
  assert.equal(jumps(crown(2))[2],62)
  assert.equal(jumps(crown(4)),null)
})
