'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {Vec3} = require('vec3')
const {measure,berth} = require('./closet.cjs')

const full = [[0,0,0,1,1,1]]
const solid = name => ({name,boundingBox:'block',shapes:full})
const air = {name:'air',boundingBox:'empty',shapes:[]}
// A room of 5 by 4 with a door in its south wall, on a plain that goes on for ever.
function world(changes={}, height=4) {
  const blockAt = p => {
    const key = [p.x,p.y,p.z].join()
    if (key in changes) return changes[key] && {...changes[key],position:p.clone()}
    const inside = p.x >= 0 && p.x < 5 && p.z >= 0 && p.z < 4, wall = !inside && p.x >= -1 && p.x <= 5 && p.z >= -1 && p.z <= 4
    if (p.x === 2 && p.z === 4 && (p.y === 64 || p.y === 65)) return {name:'oak_door',boundingBox:'block',shapes:[],position:p.clone()}
    if (p.y < 64) return {...solid('stone'),position:p.clone()}
    if (wall && p.y < 64+height || inside && p.y === 64+height) return {...solid('oak_planks'),position:p.clone()}
    return {...air,position:p.clone()}
  }
  return {blockAt,entity:{position:new Vec3(2.5,64,2.5)}}
}
const chest = {name:'chest',boundingBox:'block',shapes:[[.06,0,.06,.94,.88,.94]]}

test('the room behind the door is measured, not the country before it', () => {
  const room = measure(world(),[2,66,5])
  assert.deepEqual([room.floor.length,room.y,room.high,room.door],[20,64,4,[2,4]])
  assert.ok(room.floor.every(([x,z]) => x >= 0 && x < 5 && z >= 0 && z < 4))
})
test('chests that stand there already are part of the room', () => {
  assert.equal(measure(world({'0,64,1':chest,'0,65,1':chest}),[2,66,5]).floor.length,20)
})
test('a hole in the wall, no door or a part that is not loaded make no closet', () => {
  assert.equal(measure(world({'-1,64,2':air,'-1,65,2':air}),[2,66,5]),null)
  assert.equal(measure(world({'2,64,4':solid('stone'),'2,65,4':solid('stone')}),[2,66,5]),null)
  assert.equal(measure(world({'5,64,2':null}),[2,66,5]),null)
})
test('a chest goes on the floor or on another one, with its back to the wall', () => {
  const at = (bot,p) => berth(bot,new Vec3(...p),[1,0])
  const bot = world()
  bot.entity.position = new Vec3(1.5,64,1.5)
  assert.equal(at(bot,[0,64,1]),true)
  assert.equal(at(bot,[0,65,1]),false) // It would hang in the air.
  assert.equal(at(bot,[0,64,2]),false) // He does not stand before it.
  const stacked = world({'0,64,1':chest,'0,65,1':chest})
  stacked.entity.position = new Vec3(1.5,64,1.5)
  assert.deepEqual([64,65,66,67].map(y => at(stacked,[0,y,1])),[false,false,true,false])
  // Right under the ceiling it would not open.
  const low = world({'0,64,1':chest,'0,65,1':chest},3)
  low.entity.position = new Vec3(1.5,64,1.5)
  assert.equal(at(low,[0,66,1]),false)
})
