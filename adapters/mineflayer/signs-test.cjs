'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {Vec3} = require('vec3')
const registry = require('minecraft-data')('1.21.1')
const {labels, boards, barred, meaning, post} = require('./signs.cjs')
const {look} = require('./food.cjs')

// Chests and signs by place: [name, properties, text].
function world(blocks) {
  const blockAt = p => {
    const [name,props={},text] = blocks[[p.x,p.y,p.z].join()] ?? ['air']
    return {name,position:p.clone(),transparent:true,getProperties:() => props,...(text !== undefined ? {getSignText:() => { if (text === null) throw Error('odd'); return [text,''] }} : {})}
  }
  return {registry,blockAt,entity:{position:new Vec3(.5,64,.5),onGround:true},inventory:{selectedItem:null}}
}
const chest = (type='single',facing='south') => ['chest',{type,facing}]
const kinds = blocks => labels(world(blocks)).map(l => l.kind)

test('a sign on the front, a side, the top or the wall above says what a chest is for', () => {
  const wall = (facing,text) => ['oak_wall_sign',{facing},text]
  for (const [at,sign] of Object.entries({'2,64,1':wall('south','Private'),'3,64,0':wall('east','Private'),'2,65,0':wall('south','Private')})) {
    assert.deepEqual(kinds({'2,64,0':chest(),[at]:sign}),['private'])
  }
  assert.deepEqual(kinds({'2,64,0':chest(),'2,65,0':['spruce_sign',{rotation:3},'Private']}),['private'])
  // This one hangs on something else beside it.
  assert.deepEqual(kinds({'2,64,0':chest(),'2,64,1':wall('north','Private')}),[null])
  assert.deepEqual(kinds({'2,64,0':chest()}),[null])
})
test('one sign holds for both halves of a double chest', () => {
  // Facing south, the left half has the right one to its west.
  const [label,...rest] = labels(world({'2,64,0':chest('right'),'3,64,0':chest('left'),'3,64,1':['oak_wall_sign',{facing:'south'},'Wheat\nSeeds']}))
  assert.equal(rest.length,0)
  assert.deepEqual([label.kind,label.of,label.blocks.map(String).sort()],['item',['wheat_seeds'],['2,64,0','3,64,0']])
})
test('two signs may say the same, and when they do not, private wins', () => {
  const two = (a,b) => kinds({'2,64,0':chest('right'),'3,64,0':chest('left'),'2,64,1':['oak_wall_sign',{facing:'south'},a],'3,64,1':['oak_wall_sign',{facing:'south'},b]})[0]
  assert.deepEqual([two('Dirt','dirt'),two('dirt','egg'),two('dirt','Private'),two('unsorted','keep tidy')],['item',null,'private','unsorted'])
})
test('signs are read loosely, and private wins', () => {
  const read = text => { const {kind,of} = meaning({registry},text); return of?.join() ?? kind }
  assert.deepEqual(['Oak Logs','TORCHES','only feathers','sweet berries',"Joe's private wheat",'Misc.','shinies','constructor'].map(read),
    ['oak_log','torch','feather','sweet_berries','private','unsorted',null,null])
  assert.deepEqual(kinds({'2,64,0':chest(),'2,64,1':['oak_wall_sign',{facing:'south'},null]}),[null])
})
test('signs that stand by themselves are told apart from those at a chest', () => {
  const sign = text => ['oak_wall_sign',{facing:'south'},text]
  const seen = boards(world({'2,64,0':chest(),'2,64,1':sign('Wheat'),'5,64,5':sign('Beet\nfarm'),'6,64,5':['oak_sign',{rotation:3},'Tree farm'],'8,64,5':sign('')}))
  assert.deepEqual(seen.signs.map(s => [s.position.join(),s.text]).sort(),[['5,64,5','Beet farm'],['6,64,5','Tree farm']])
})
test('a word split in two is still the same thing', () => {
  const read = text => meaning({registry},text).of ?? null
  assert.deepEqual(['Beet root\nseeds','Beet seeds','Beet root','Cobble stone','Beet root and beet root seeds','Beet stuff'].map(read),
    [['beetroot_seeds'],['beetroot_seeds'],['beetroot'],['cobblestone'],['beetroot','beetroot_seeds'],null])
})
test('a sign may name a group of things, or several', () => {
  const read = text => meaning({registry},text).of ?? null
  assert.deepEqual(['seeds','Wheat and hay','Wheat Hay','wheat seeds & beetroot seeds','LOGS','Oak planks, planks','Blocks only','non-blocks','Food','stone','iron','flint and steel','wheat and shinies','and'].map(read),
    [['seeds'],['hay','wheat'],['hay','wheat'],['beetroot_seeds','wheat_seeds'],['logs'],['oak_planks','planks'],['blocks'],['non blocks'],['food'],['stones'],['iron'],['flint_and_steel'],null,null])
})
test('every item is of one kind, and the stack sizes are right', () => {
  const {kinds,stacks} = require('../../knowledge/minecraft/java-1.21.1.json'), items = registry.itemsArray.filter(i => i.name !== 'air')
  assert.deepEqual(Object.values(kinds).flat().sort(),items.map(i => i.name).sort())
  for (const size of [1,16]) assert.deepEqual([...stacks[size]].sort(),items.filter(i => i.stackSize === size).map(i => i.name).sort())
})
test('a private chest is not opened, whatever the plan says', async () => {
  const bot = world({'2,64,0':chest(),'2,64,1':['oak_wall_sign',{facing:'south'},'private']})
  bot.openContainer = async () => assert.fail('opened')
  assert.equal(barred(bot,bot.blockAt(new Vec3(2,64,0))),true)
  await assert.rejects(look(bot,{position:[2,64,0]},new AbortController().signal),/chest-private/)
})
test('"Stone" on a sign means every kind of stone, and cobblestone is still only that', () => {
  const said = text => meaning(world({}),text)
  assert.deepEqual([said('Stone'),said('stones'),said('Cobblestone'),said('Stone and dirt')].map(m => m.of),[['stones'],['stones'],['cobblestone'],['dirt','stones']])
})
test('he writes only what a sign can say about items, and only on a chest without one', async () => {
  const signal = new AbortController().signal, bare = {'2,64,0':chest('single','west')}
  const signed = {...bare,'1,64,0':['oak_wall_sign',{facing:'west'},'Dirt']}
  for (const [blocks,text,reason] of [[bare,'private',/invalid-command/],[bare,'keep out',/invalid-command/],[bare,'wheat seeds and more',/invalid-command/],
    [{},'dirt',/chest-changed/],[signed,'dirt',/chest-blocked/],[bare,'dirt',/chest-blocked/]]) { // The last time he has no sign.
    const bot = world(blocks); bot.inventory.items = () => blocks === signed ? [{name:'oak_sign'}] : []
    await assert.rejects(post(bot,{position:[2,64,0],text},signal),reason)
  }
})

test('the chests of a furnace that runs by itself are told apart', () => {
  const said = text => meaning({registry},text).kind
  assert.deepEqual(['Unsmelted','Fuel','Smelted','Private fuel','Unsorted'].map(said),['ore','fuel','smelted','private','unsorted'])
})

test('minerals, soil and mob drops are kinds of things', () => {
  const said = text => meaning({registry},text).of
  assert.deepEqual(['Minerals','Soil','Mob drops','drops','soil and sand'].map(said),[['minerals'],['soil'],['mob drops'],['mob drops'],['sand','soil']])
})
