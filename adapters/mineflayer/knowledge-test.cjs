'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const {EventEmitter} = require('node:events')
const {Vec3} = require('vec3')
const knowledge = require('./knowledge.cjs')
const {craft} = require('./craft.cjs')
const data = require('minecraft-data')('1.21.1')
const cases = name => JSON.parse(fs.readFileSync(path.join(knowledge.ROOT,'conformance',name+'.json'))).cases
const base = () => structuredClone(knowledge.resolve())
const override = () => ({schema_version:1,kind:'override',scope:{domain:'minecraft',layer:'agent',id:'a'},policy:{}})

function copy(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(),'knowledge-'))
  t.after(() => { fs.rmSync(root,{recursive:true}); knowledge.use() })
  fs.cpSync(knowledge.ROOT,root,{recursive:true})
  return root
}
function edit(root,name,change) {
  const file = path.join(root,name), value = JSON.parse(fs.readFileSync(file))
  change(value)
  fs.writeFileSync(file,JSON.stringify(value))
}

test('conformance: overrides resolve like the Python loader', () => {
  const {mechanics,policy} = base()
  for (const c of cases('resolution')) {
    const merged = knowledge.compose(mechanics,policy,c.overrides).policy
    for (const [at,expected] of Object.entries(c.expect)) {
      assert.deepEqual(at.split('/').reduce((v,k) => v[k],merged),expected,c.name)
    }
  }
})
test('conformance: every invalid case is refused', () => {
  for (const c of cases('invalid')) {
    const all = {...base(),override:override()}
    const keys = c.path.split('/'), last = keys.pop()
    keys.reduce((v,k) => v[k],all[c.target])[last] = c.value
    assert.throws(() => knowledge.compose(all.mechanics,all.policy,[all.override]),/knowledge/,c.name)
  }
})
test('duplicate keys, unknown versions and missing agents are refused', t => {
  assert.throws(() => knowledge.parse('{"a":{"b":1,"b":2}}'),/Duplicate/)
  assert.deepEqual(knowledge.parse('{"a":"{\\"b\\":1,","b":[{"a":1},{"a":2}]}').b,[{a:1},{a:2}])
  assert.throws(() => knowledge.resolve({version:'1.20.1'}),/Unsupported/)
  assert.throws(() => knowledge.resolve({agent:'nobody'}),/ENOENT/)
  assert.throws(() => knowledge.resolve({agent:'../adam'}),/identifier/)
  assert.ok(knowledge.resolve({agent:'adam'}))
})
test('every named block and item exists in the pinned game version', () => {
  const {mechanics:m} = knowledge.resolve()
  for (const [group,names] of Object.entries(m.blocks)) for (const n of names) assert.ok(data.blocksByName[n],`${group}: ${n}`)
  for (const n of [...Object.keys(m.recipes),...Object.keys(m.gather),...Object.keys(m.wood)]) assert.ok(data.itemsByName[n],n)
  assert.equal(m.protocol,data.version.version)
})
test('invalid knowledge ends the session before a connection exists', () => {
  const sent = []
  let created = false
  require('./bridge.cjs').session({action:'inspect',config:{version:'9.9.9',auth_ui:'terminal'}},
    () => { created = true },e => sent.push(e),() => {})
  assert.equal(created,false)
  assert.deepEqual(sent.map(e => [e.event,e.result.failure]),[['end','knowledge-invalid']])
})

function smith(stock) {
  const bot = new EventEmitter()
  Object.assign(bot,{registry:data,health:20,time:{isDay:true},game:{dimension:'overworld',gameMode:'survival'},
    entity:{onGround:true},inventory:{},lookAt:async () => {}})
  bot.blockAt = p => ({name:'crafting_table',position:p})
  bot.blockAtCursor = () => ({position:new Vec3(1,64,0)})
  require('./craft-fixture.cjs').installGrid(bot,stock)
  require('mineflayer/lib/plugins/craft')(bot)
  return bot
}
const order = (product,ingredient,used,before,after) =>
  ({product,ingredient,used,made:1,before,after,minimumHealth:20,station:[1,64,0]})
const run = (bot,plan) => craft(bot,plan,new AbortController().signal)

test('new recipes craft after a JSON change only', async t => {
  const furnace = order('stone_hoe','cobblestone',2,{cobblestone:3,stick:2},{cobblestone:1,stone_hoe:1})
  await assert.rejects(run(smith({cobblestone:3,stick:2}),furnace),/invalid-command/)
  const root = copy(t)
  edit(root,'minecraft/java-1.21.1.json',m => {
    m.recipes.stone_hoe = {made:1,inputs:[{item:'cobblestone',count:2},{item:'stick',count:2}],station:'crafting_table'}
    m.recipes.wooden_axe = {made:1,inputs:[{item:'$planks',count:3},{item:'stick',count:2}],station:'crafting_table'}
  })
  knowledge.use({root})
  let bot = smith({cobblestone:3,stick:2})
  await run(bot,furnace)
  assert.equal(bot.crafts,1)
  bot = smith({birch_planks:3,stick:2})
  await run(bot,order('wooden_axe','birch_planks',3,{birch_planks:3,stick:2},{wooden_axe:1}))
  assert.equal(bot.crafts,1)
})
test('knowledge cannot invent a recipe the game does not have', async t => {
  const root = copy(t)
  edit(root,'minecraft/java-1.21.1.json',m => {
    m.recipes.furnace = {made:1,inputs:[{item:'cobblestone',count:2}],station:'crafting_table'}
  })
  knowledge.use({root})
  const bot = smith({cobblestone:9})
  await assert.rejects(run(bot,order('furnace','cobblestone',2,{cobblestone:9},{cobblestone:7,furnace:1})),/recipe-unavailable/)
  assert.equal(bot.crafts,0)
})
