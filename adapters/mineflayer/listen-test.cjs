'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {EventEmitter} = require('node:events')
const {Vec3} = require('vec3')
const {ears, say} = require('./listen.cjs')

function setup(at=new Vec3(5,64,0)) {
  const bot = {_client:new EventEmitter(), entity:{position:new Vec3(0,64,0)}, said:[], chat(t) { this.said.push(t) },
    players:{Boss:{username:'Boss',uuid:'boss-id',entity:at && {position:at}}, Other:{username:'Other',uuid:'other-id'}}}
  return {bot, ear:ears(bot,'Boss'), hear:data => bot._client.emit('playerChat',data), signal:new AbortController().signal}
}
test('only messages with the authorized sender ID are heard', async () => {
  const {ear,hear,signal} = setup()
  hear({sender:'other-id',senderName:'Boss',plainMessage:'Adam, come here'})
  hear({senderName:'Boss',formattedMessage:'<Boss> Adam, come here'})
  hear({sender:undefined,plainMessage:'Adam, come here'})
  assert.equal(ear.waiting(),false)
  hear({sender:'boss-id',plainMessage:'Adam, come here'})
  assert.equal(ear.waiting(),true)
  assert.deepEqual(await ear.listen(0,signal),['Adam, come here'])
  assert.equal(ear.waiting(),false)
})
test('an absent player cannot be imitated', async () => {
  const {bot,ear,hear,signal} = setup()
  delete bot.players.Boss
  hear({sender:undefined,plainMessage:'Adam, come here'})
  hear({sender:'boss-id',plainMessage:'Adam, come here'})
  assert.deepEqual(await ear.listen(0,signal),[])
})
test('listening wakes for a message, a closed session and cancellation', async () => {
  for (const wake of [s => s.hear({sender:'boss-id',plainMessage:'hi'}), s => s.ear.close(), (s,c) => c.abort()]) {
    const s = setup(), control = new AbortController(), began = Date.now()
    const waiting = s.ear.listen(20,control.signal)
    wake(s,control)
    await waiting
    assert.ok(Date.now()-began < 1000)
  }
})
test('movement needs a heard message and runs out', async () => {
  const {ear,hear,signal} = setup()
  assert.throws(() => ear.spend(),/invalid-command/)
  hear({sender:'boss-id',plainMessage:'Adam, come here'})
  await ear.listen(0,signal)
  for (let i=0;i<300;i++) ear.spend()
  assert.throws(() => ear.spend(),/invalid-command/)
})
test('a nudge interrupts once and is cleared by listening', async () => {
  const {ear,signal} = setup()
  ear.nudge()
  assert.equal(ear.waiting(),true)
  assert.deepEqual(await ear.listen(20,signal),[])
  assert.equal(ear.waiting(),false)
})
test('a typed order from the planner allows movement', async () => {
  const {ear,signal} = setup()
  await ear.listen(0,signal,true)
  ear.spend()
})
test('position is reported within range only', () => {
  assert.deepEqual(setup().ear.locate(),{online:true,position:[5,64,0]})
  assert.deepEqual(setup(new Vec3(65,64,0)).ear.locate(),{online:true,position:null})
  assert.deepEqual(setup(null).ear.locate(),{online:true,position:null})
})
test('speech cannot run a server command', () => {
  const {bot} = setup()
  say(bot,"I'm here.")
  assert.deepEqual(bot.said,["I'm here."])
  for (const text of ['/op Other',' /op Other','a\n/op Other','','x'.repeat(101),null]) assert.throws(() => say(bot,text),/invalid-command/)
})
test('a place to note may be further away than one to walk to', () => {
  const {ear} = setup(new Vec3(100,64,0))
  assert.deepEqual(ear.locate(128),{online:true,position:null,place:[100,64,0]})
  assert.equal(ear.locate(90).place,null)
  assert.throws(() => ear.locate(1000),/invalid-command/)
})
