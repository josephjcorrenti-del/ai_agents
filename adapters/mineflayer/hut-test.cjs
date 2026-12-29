'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {Vec3} = require('vec3')
const {huts, shut, open, inside} = require('./hut.cjs')
const {sealed} = require('./shelter.cjs')
const {settle} = require('./bag.cjs')
const Block = require('prismarine-block')('1.21.1')
const data = require('minecraft-data')('1.21.1')
const signal = new AbortController().signal

function setup(change={}, bag={dirt:12}) {
  const cells = new Map(Object.entries(change)), slots = Array(46).fill(null)
  Object.entries(bag).forEach(([name,count],i) => { slots[36+i] = {name,count,slot:36+i,type:data.itemsByName[name].id,maxDurability:data.itemsByName[name].maxDurability,durabilityUsed:0,enchants:[]} })
  const items = () => slots.filter(i => i?.count)
  const blockAt = p => {
    const {x,y,z} = p.floored(), name = cells.get([x,y,z].join()) ?? (y > 63 ? 'air' : y === 63 ? 'grass_block' : 'dirt')
    const b = Block.fromStateId(data.blocksByName[name].defaultState,0)
    b.position = new Vec3(x,y,z)
    return b
  }
  const bot = {blockAt,cells,entities:{},entity:{position:new Vec3(.5,64,.5),onGround:true},game:{dimension:'overworld',gameMode:'survival'},registry:data,
    inventory:{items,slots},QUICK_BAR_START:36,heldItem:null,waitForTicks:async () => {},clearControlStates() {},setControlState() {},
    lookAt:async at => { bot.aim = at },
    equip:async item => { bot.heldItem = item },
    // The block the aim touches, seen from the middle of the cell.
    blockAtCursor:() => { const p = bot.aim, c = new Vec3(.5,65.62,.5); return blockAt(p.plus(p.minus(c).normalize().scaled(.02))) },
    placeBlock:async (b,face) => {
      const at = b.position.plus(face).toArray().join()
      assert.equal(blockAt(b.position).boundingBox,'block','placed against nothing')
      cells.set(at,bot.heldItem.name); bot.heldItem.count--
    },
    dig:async b => { cells.set(b.position.toArray().join(),'air') }}
  return bot
}
const here = bot => huts(bot).some(p => p.join() === '0,0')

test('he closes himself in on open ground with ten blocks and takes every one back', async () => {
  const bot = setup(), shell = await shut(bot,signal)
  assert.equal(shell.length,10)
  assert.ok(sealed(bot) && inside(bot))
  assert.deepEqual(await open(bot,shell,signal),[])
  assert.ok(!inside(bot) && [...bot.cells.values()].every(name => name === 'air'))
})
test('he needs enough loose blocks, and a pickaxe for stone', () => {
  assert.ok(here(setup()))
  assert.ok(!here(setup({},{dirt:9})))
  assert.ok(!here(setup({},{gravel:20})))
  assert.ok(!here(setup({},{cobblestone:20})))
  assert.ok(here(setup({},{cobblestone:20,stone_pickaxe:1})))
})
test('a wall that is there already saves blocks and stays', async () => {
  const bot = setup({'1,64,0':'oak_planks','1,65,0':'oak_planks'},{dirt:8}), shell = await shut(bot,signal)
  assert.equal(shell.length,8)
  await open(bot,shell,signal)
  assert.equal(bot.cells.get('1,64,0'),'oak_planks')
})
test('crops, torches, doors, farmland and edges are left alone', () => {
  for (const [at,name] of [['1,64,0','wheat'],['1,64,0','torch'],['0,64,1','oak_door'],['0,65,1','water'],['1,63,0','farmland'],['1,63,0','air'],['0,63,0','farmland']]) {
    assert.ok(!here(setup({[at]:name})),`${name} at ${at}`)
  }
})
test('something else in the place of his block is not dug', async () => {
  const bot = setup(), shell = await shut(bot,signal)
  bot.cells.set('1,64,0','chest')
  await open(bot,shell,signal)
  assert.equal(bot.cells.get('1,64,0'),'chest')
})
test('a server that does not say what is in his bag stops nothing', async () => {
  assert.equal(await settle({}),false)
  assert.equal(await settle({_syncWindow:async () => {}}),true)
  assert.equal(await settle({_syncWindow:() => new Promise(() => {})},20),false)
  assert.equal(await settle({_syncWindow:async () => { throw Error('Event setWindowItems:0 did not fire within timeout of 20000ms') }}),false)
  const bot = setup()
  bot._syncWindow = async () => { throw Error('no answer') }
  assert.equal((await shut(bot,signal)).length,10)
  const other = setup(), shell = [], equip = other.equip
  other.equip = async (...a) => { if (shell.length === 2) throw Error('no answer'); await equip(...a); other.heldItem = {...other.heldItem,slot:-1,count:9} }
  await assert.rejects(shut(other,signal,shell),/shelter-blocked/)
  assert.equal(shell.length,2)
})
test('what he placed is known when he is cut short', async () => {
  const bot = setup(), stop = new AbortController(), shell = [], place = bot.placeBlock
  bot.placeBlock = async (...a) => { await place(...a); if (shell.length === 3) stop.abort(Error('danger')) }
  await assert.rejects(shut(bot,stop.signal,shell),/danger/)
  assert.equal(shell.length,4)
  assert.deepEqual(await open(bot,shell,signal),[])
})
