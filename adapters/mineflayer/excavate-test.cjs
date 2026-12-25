'use strict'
const test=require('node:test')
const assert=require('node:assert/strict')
const {stepPlan}=require('./excavate.cjs')
class Point {
  constructor(x,y,z){Object.assign(this,{x,y,z})}
  offset(x,y,z){return new Point(this.x+x,this.y+y,this.z+z)}
}
const start=new Point(0,63,0)
function field(height, cap='air') {
  return {blockAt(p){
    const name=p.z===-1 && p.y>=62 && p.y<=height?'sand':p.z===-1 && p.y===height+1?cap:p.y<62?'stone':'air'
    return {name,transparent:false,boundingBox:'block',shapes:[[0,0,0,1,1,1]],material:'mineable/pickaxe',getProperties:()=>({})}
  }}
}
test('open sand column is cut top down',()=>{
  const plan=stepPlan(field(67),start,'north')
  assert.deepEqual(plan.cuts.map(p=>p.y),[67,66,65,64,63,62])
})
test('tall or capped gravity column is rejected',()=>{
  assert.equal(stepPlan(field(70),start,'north'),null)
  assert.equal(stepPlan(field(66,'stone'),start,'north'),null)
})

test('a point that shows another block is not aimed at again',() => {
  const {sideAim} = require('./mining.cjs'), {Vec3} = require('vec3')
  const p = new Vec3(0,64,-1)
  const bot = {entity:{position:new Vec3(.5,64,.5),eyeHeight:1.62},blockAt:() => null,world:{raycast:() => ({position:p})}}
  const first = sideAim(bot,p).point, second = sideAim(bot,p,[first]).point
  assert.ok(first && second && !first.equals(second))
})
