'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {EventEmitter} = require('node:events')
const {Vec3} = require('vec3')
const registry = require('minecraft-data')('1.21.1')
const {herd, strike, shake} = require('./hunt.cjs')
const signal = new AbortController().signal

function setup(animals, blocks={}, walled=false) {
  const bot = Object.assign(new EventEmitter(),{registry,hits:0,health:20,
    entity:{position:new Vec3(.5,64,.5),eyeHeight:1.62},entities:{},
    blockAt:p => ({name:blocks[[p.x,p.y,p.z].join()] ?? 'air'}),
    world:{raycast:() => walled ? {} : null},
    inventory:{items:() => []},lookAt:async () => {},waitForTicks:async () => {},
    attack(e) { bot.hits++; if (--e.life <= 0) { delete bot.entities[e.id]; bot.emit('entityDead',e) } }})
  animals.forEach(({name='sheep',at=[2,64,.5],...rest},id) => {
    bot.entities[id+1] = {id:id+1,name,position:new Vec3(...at),height:1.3,life:3,...rest}
  })
  return bot
}
const items = bot => herd(bot).map(a => a.item)

test('names the wool an animal would give', () => {
  assert.deepEqual(items(setup([{},{metadata:{17:15},at:[5,64,0]},{metadata:{17:7},at:[9,64,0]}])),['white_wool','black_wool','gray_wool'])
})
test('spares babies, named, shorn and penned animals, and everything that is no quarry', () => {
  assert.deepEqual(items(setup([{metadata:{16:true}},{metadata:{2:'Dolly'}},{metadata:{17:16}},{name:'cow'},{name:'player'},{name:'zombie'}])),[])
  for (const pen of ['oak_fence','spruce_fence_gate','cobblestone_wall']) assert.deepEqual(items(setup([{}],{'4,64,1':pen})),[])
  assert.deepEqual(items(setup([{}],{},true)),[])
})
test('strikes until the animal is dead', async () => {
  const bot = setup([{}])
  const result = await strike(bot,{target:1,item:'white_wool',weapon:null},signal)
  assert.deepEqual([result.hits,result.killed,bot.listenerCount('entityDead')],[3,true,0])
})
test('refuses anything that is not the chosen quarry in reach', async () => {
  const order = {target:1,item:'white_wool',weapon:null}
  for (const [bot,plan] of [[setup([{name:'player'}]),order],[setup([{metadata:{2:'Dolly'}}]),order],[setup([{}]),{...order,item:'black_wool'}],
    [setup([{at:[8,64,.5]}]),order],[setup([]),order]]) {
    await assert.rejects(strike(bot,plan,signal),/target-lost/)
    assert.equal(bot.hits,0)
  }
  await assert.rejects(strike(setup([{}]),{...order,weapon:'tnt'},signal),/invalid-command/)
})
test('stops when the owner calls', async () => {
  const bot = setup([{}])
  await assert.rejects(strike(bot,{target:1,item:'white_wool',weapon:null},signal,() => true),/target-lost/)
  assert.equal(bot.hits,0)
})

// A sheep on three layers of leaves over flat stone. Cutting makes it sink.
function treed(leaf) {
  const Block = require('prismarine-block')('1.21.1'), cells = {}
  for (let x=1;x<=3;x++) for (let z=-1;z<=1;z++) for (const y of [66,67]) cells[`${x},${y},${z}`] = leaf
  const bot = setup([{at:[2.5,68,.5]}])
  bot.blockAt = at => {
    const p = at.floored(), [name,properties={}] = [cells[`${p.x},${p.y},${p.z}`] ?? (p.y < 64 ? 'stone' : 'air')].flat()
    return Object.assign(Block.fromProperties(registry.blocksByName[name].id,properties,0),{position:p})
  }
  bot.world.raycast = (eye,way,range) => {
    for (let d=0;d<=range;d+=.02) { const b = bot.blockAt(eye.plus(way.scaled(d))); if (b.name !== 'air') return b }
    return null
  }
  bot.lookAt = async p => { bot.view = p }
  bot.blockAtCursor = range => { const eye = bot.entity.position.offset(0,1.62,0); return bot.world.raycast(eye,bot.view.minus(eye).normalize(),range) }
  bot.dug = []
  bot.dig = async b => {
    bot.dug.push(b.name); cells[`${b.position.x},${b.position.y},${b.position.z}`] = 'air'
    const s = bot.entities[1].position
    while ([-.44,.44].every(a => [-.44,.44].every(c => bot.blockAt(s.offset(a,-.05,c)).name === 'air'))) s.y -= 1
  }
  return bot
}
const leaves = persistent => ['spruce_leaves',{persistent,waterlogged:false,distance:1}]
test('cuts the leaves under a sheep until it is within reach', async () => {
  const bot = treed(leaves(false))
  assert.equal(herd(treed(leaves(false)))[0]?.perched ?? true,true)
  const result = await shake(bot,{target:1,item:'white_wool'},signal)
  assert.equal(result.reached,true)
  assert.deepEqual(result.leaves,['spruce_leaves'])
  assert.ok(result.cut > 0 && result.cut <= 12)
})
test('never cuts placed leaves or other blocks to get at a sheep', async () => {
  for (const block of [leaves(true),'oak_planks']) {
    const bot = treed(block)
    await assert.rejects(shake(bot,{target:1,item:'white_wool'},signal),/target-lost/)
    assert.deepEqual(bot.dug,[])
  }
  const named = treed(leaves(false))
  named.entities[1].metadata = {2:'Dolly'}
  await assert.rejects(shake(named,{target:1,item:'white_wool'},signal),/target-lost/)
  assert.deepEqual(named.dug,[])
})
