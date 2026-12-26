'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {EventEmitter} = require('node:events')
const {Vec3} = require('vec3')
const {watch, fight} = require('./danger.cjs')
const signal = new AbortController().signal

function setup(name='zombie', at=[4,64,0]) {
  const bot = Object.assign(new EventEmitter(),{health:20,time:{isDay:true},wall:false,blockAt:() => null,hits:[],inventory:{items:() => []},
    entity:{position:new Vec3(0,64,0),eyeHeight:1.62},entities:{1:{id:1,name,height:1.8,position:new Vec3(...at)}},
    world:{raycast:() => bot.wall ? {} : null}, lookAt:async () => {}, attack:e => bot.hits.push(e.name), waitForTicks:async () => {}})
  let alarms = 0, dying = 0
  const guard = watch(bot,{zombie:8,creeper:10,spider:8,enderman:6},() => alarms++,() => dying++)
  const hurt = health => { bot.health = health; bot.emit('health') }
  return {bot,guard,hurt,alarms:() => alarms,dying:() => dying}
}
test('visible hostile mobs within their distance raise the alarm', () => {
  const s = setup()
  for (let i=0;i<5;i++) s.bot.emit('physicsTick')
  assert.equal(s.alarms(),1)
  assert.equal(s.guard.nearby()[0].name,'zombie')
  s.bot.wall = true
  assert.equal(s.guard.nearby().length,1,'heard up close')
  assert.deepEqual(setup('creeper',[0,60,0]).guard.nearby().length,1)
  s.bot.entities[1].position = new Vec3(7,64,0)
  assert.deepEqual(s.guard.nearby(),[])
  s.bot.entities[1].position = new Vec3(0,60,0)
  assert.deepEqual(s.guard.nearby(),[],'below the ground')
  assert.deepEqual(setup('zombie',[9,64,0]).guard.nearby(),[])
  assert.deepEqual(setup('cow').guard.nearby(),[])
})
test('calm mobs matter only after an injury, spiders also at night', () => {
  for (const name of ['spider','enderman']) {
    const s = setup(name)
    assert.equal(s.guard.nearby().length,0)
    s.bot.time.isDay = false
    assert.equal(s.guard.nearby().length,name === 'spider' ? 1 : 0)
    s.hurt(17)
    assert.equal(s.guard.nearby().length,1)
  }
})
test('nearly dying is reported once per injury and never on healing', () => {
  const s = setup()
  s.hurt(5); assert.equal(s.dying(),0)
  s.hurt(3); assert.equal(s.dying(),1)
  s.hurt(4); assert.equal(s.dying(),1)
})
test('only listed mobs in reach are hit, creepers never', async () => {
  const near = setup('zombie',[1.5,64,0]), far = setup('zombie',[6,64,0])
  await fight(near.bot,{foes:['zombie'],weapon:null,retreat:6},signal)
  assert.ok(near.bot.hits.length > 5)
  await fight(far.bot,{foes:['zombie'],weapon:null,retreat:6},signal)
  assert.equal(far.bot.hits.length,0)
  await assert.rejects(fight(near.bot,{foes:['creeper'],weapon:null,retreat:6},signal),/invalid-command/)
  near.bot.hits = []; near.bot.health = 6
  await fight(near.bot,{foes:['zombie'],weapon:null,retreat:6},signal)
  assert.equal(near.bot.hits.length,0)
})
test('a fight ends when a creeper comes close', async () => {
  const {bot} = setup('zombie',[1.5,64,0])
  bot.entities[2] = {id:2,name:'creeper',height:1.7,position:new Vec3(3,64,0)}
  await fight(bot,{foes:['zombie'],weapon:null,retreat:6},signal)
  assert.equal(bot.hits.length,0)
})
test('a cornered player hits a creeper once and then gets away', async () => {
  const {bot} = setup('creeper',[1.5,64,0])
  await fight(bot,{foes:['creeper'],weapon:null,retreat:6,cornered:true},signal)
  assert.equal(bot.hits.length,1)
})
test('he waits for a mob on its way, but not forever', async () => {
  const plan = {foes:['zombie'],weapon:null,retreat:6}
  for (const [patience,struck] of [[100,true],[20,false]]) {
    const {bot} = setup('zombie',[7,64,0])
    let ticks = 0
    bot.waitForTicks = async () => { ticks++; bot.entities[1].position.x = Math.max(1.5,7-ticks*.1) }
    await fight(bot,{...plan,patience},signal)
    assert.equal(bot.hits.length > 0,struck)
  }
  const {bot} = setup('zombie',[7,64,0])
  let ticks = 0
  bot.waitForTicks = async () => { ticks++ }
  await fight(bot,{...plan,patience:100},signal)
  assert.equal(ticks,100)
  for (const bad of [{patience:101},{patience:5},{patience:'50'},{alone:1}]) await assert.rejects(fight(bot,{...plan,...bad},signal),/invalid-command/)
})
test('a duel ends when a second mob or a creeper comes close', async () => {
  for (const [name,alone,struck,far=4] of [['creeper',true,false,11],['creeper',true,true,13],['zombie',true,true,9],['zombie',true,false],['zombie',false,true],['enderman',true,true],['creeper',true,false]]) {
    const {bot} = setup('zombie',[1.5,64,0])
    bot.entities[2] = {id:2,name,height:1.8,position:new Vec3(far,64,0)}
    await fight(bot,{foes:['zombie'],weapon:null,retreat:6,patience:100,alone},signal)
    assert.equal(bot.hits.length > 0,struck)
  }
})
test('unknown mobs and wild distances are refused', () => {
  for (const wary of [null,{cow:8},{zombie:99},{zombie:'8'}]) assert.throws(() => watch(new EventEmitter(),wary),/invalid-command/)
})
