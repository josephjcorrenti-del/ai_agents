'use strict'
const test = require('node:test')
const assert = require('node:assert')
const {EventEmitter} = require('node:events')
const registry = require('minecraft-data')('1.21.1')
const {cookbook, fill} = require('./cookbook.cjs')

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
