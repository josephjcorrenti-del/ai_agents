'use strict'
const test = require('node:test')
const assert = require('node:assert')
const {EventEmitter} = require('node:events')
const registry = require('minecraft-data')('1.21.1')
const {cookbook, fill, mend} = require('./cookbook.cjs')

const slot = (name,itemCount=1) => ({itemCount,itemId:registry.itemsByName[name]?.id ?? 99999,addedComponentCount:0})
const shapeless = (cells,makes,extra={}) => ({name:'pack:x',type:'minecraft:crafting_shapeless',data:{ingredients:cells.map(c => c.map(n => slot(n))),result:slot(makes),...extra}})
function told(recipes) {
  const bot = {registry,_client:new EventEmitter()}
  cookbook(bot)
  if (recipes) bot._client.emit('declare_recipes',{recipes})
  return bot.cookbook
}

test('the grid is read row by row, and one kind is chosen for each cell',() => {
  // The packet nests by width, though the cells come row by row.
  const cells = ['stone','stone','stone',null,'stick',null].map(n => n ? [slot(n),slot('dirt')] : [])
  const book = told([{name:'pack:x',type:'minecraft:crafting_shaped',data:{gridWidth:3,gridHeight:2,ingredients:[cells.slice(0,2),cells.slice(2,4),cells.slice(4)],result:slot('bell',2)}}])
  const recipe = book.find('bell',2,{stone:2,dirt:1,stick:1})
  assert.deepStrictEqual(recipe.grid(3),['stone','stone','dirt',null,'stick',null,null,null,null])
  const found = book.find('bell',2,{stone:3,dirt:1})
  assert.ok(found.table)
  assert.deepStrictEqual(found.grid(3),['stone','stone','stone',null,'dirt',null,null,null,null])
  assert.strictEqual(book.find('bell',1,{stone:3,dirt:1}),null)
})
test('a choice that is needed elsewhere is given back',() => {
  assert.deepStrictEqual(fill([['a','b'],['a']],{a:1,b:1}),['b','a'])
  assert.strictEqual(fill([['a']],{a:1,b:1}),null)
  assert.strictEqual(fill([['a'],['a']],{a:1}),null)
})
test('unknown things are counted, not guessed',() => {
  const report = told([shapeless([['mod_ore']],'bell'),shapeless([['dirt']],'mod_item'),
    shapeless([['dirt']],'bell',{result:{...slot('bell'),addedComponentCount:1}}),shapeless([['dirt']],'bell')]).report()
  assert.deepStrictEqual([report.total,report.strange,report.complete],[1,3,true])
  const cut = told([shapeless([['dirt']],'bell'),{name:'mod:x',type:77},shapeless([['dirt']],'stick')]).report()
  assert.deepStrictEqual([cut.total,cut.strange,cut.complete],[1,1,false])
})
test('long lists come in pages, and a silent server gives an empty book',() => {
  const book = told(Array.from({length:700},() => shapeless([['dirt']],'bell')))
  assert.deepStrictEqual([book.report(0).recipes.length,book.report(600).recipes.length,book.report(0).sets.length],[600,100,1])
  assert.strictEqual(told().report().total,0)
  assert.throws(() => book.report(-1),/invalid-command/)
})
test('a pickaxe digs ore and obsidian at its own speed',() => {
  mend('1.21.1')
  const Block = require('prismarine-block')(require('prismarine-registry')('1.21.1'))
  const time = (block,tool) => new Block(registry.blocksByName[block].id,0,0).digTime(registry.itemsByName[tool]?.id ?? null,false,false,false)
  assert.deepStrictEqual([time('obsidian','diamond_pickaxe'),time('diamond_ore','iron_pickaxe'),time('stone','iron_pickaxe')],[9400,750,400])
})
test('the bytes of a real server are understood',() => {
  mend('1.21.1')
  mend('1.21.1') // Harmless a second time.
  const {createDeserializer} = require('minecraft-protocol')
  const text = value => [value.length,...Buffer.from(value)], item = name => {
    const id = registry.itemsByName[name].id
    return [1,...(id < 128 ? [id] : [id&127|128,id>>7]),0,0]
  }
  // Written by hand after the game's own order of kinds: 15 is smelting, 20 smithing. The library alone gets both wrong.
  const bytes = Buffer.from([0x77,2,
    ...text('minecraft:a'),15,0,0,1,...item('raw_iron'),...item('iron_ingot'),0,0,0,0,200,1,
    ...text('minecraft:b'),20,1,...item('stick'),1,...item('dirt'),1,...item('stone'),...item('bell')])
  const {data,metadata} = createDeserializer({state:'play',version:'1.21.1',isServer:false}).parsePacketBuffer(bytes)
  assert.strictEqual(metadata.size,bytes.length)
  const report = told(data.params.recipes).report()
  assert.deepStrictEqual(report.recipes.map(r => [r.kind,r.makes]),[['smelted','iron_ingot'],['smithed','bell']])
})
