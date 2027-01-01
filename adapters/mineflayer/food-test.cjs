'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {Vec3} = require('vec3')
const {containers, take, eat, store, withdraw, look, unplace} = require('./food.cjs')
const registry = require('minecraft-data')('1.21.1')
const signal = new AbortController().signal

function setup({chest={}, stock={}, wall=false, lid=false, food=10, room=20}={}) {
  const at = new Vec3(2,64,0), held = {...stock}
  const name = p => p.equals(at) ? 'chest' : wall && p.x === 1 || lid && p.equals(at.offset(0,1,0)) ? 'stone' : p.y < 64 ? 'stone' : 'air'
  const blockAt = p => ({name:name(p.floored()),position:p.floored(),transparent:name(p.floored()) !== 'stone'})
  const list = o => Object.entries(o).filter(([,n]) => n).map(([n,count]) => ({name:n,count,type:registry.itemsByName[n].id}))
  const bot = {registry,food,opened:0,closed:0,blockAt,currentWindow:null,_syncWindow:async () => {},
    entity:{position:new Vec3(.5,64,.5),eyeHeight:1.62,onGround:true},
    QUICK_BAR_START:36,setQuickBarSlot:() => { bot.heldItem = null },inventory:{slots:Array(45).fill(null),items:() => list(held),selectedItem:null,emptySlotCount:() => room},
    lookAt:async () => {}, waitForTicks:async () => {}, equip:async i => { bot.heldItem = i },
    consume:async () => { held[bot.heldItem.name]--; bot.food += 3 },
    world:{raycast(eye,way,range) {
      for (let d=0;d<=range;d+=.02) { const b = blockAt(eye.plus(way.scaled(d))); if (b.name !== 'air') return b }
      return null
    }},
    openContainer:async () => { bot.opened++; return {containerItems:() => list(chest),withdraw:async (id,_,n) => {
      const item = registry.items[id].name; chest[item] -= n; held[item] = (held[item] ?? 0)+n
    },deposit:async (id,_,n) => { const item = registry.items[id].name; held[item] -= n; chest[item] = (chest[item] ?? 0)+n }} }, closeWindow:async () => { bot.closed++ }}
  return {bot,held,chest,plan:{position:[2,64,0],wanted:['cooked_porkchop','beef'],limit:5}}
}
test('only wanted food leaves the chest, best first and within the limit', async () => {
  const {bot,held,chest,plan} = setup({chest:{porkchop:1,beef:9,cooked_porkchop:2,leather:1}})
  assert.deepEqual(await take(bot,plan,signal),{cooked_porkchop:2,beef:3})
  assert.deepEqual(held,{cooked_porkchop:2,beef:3})
  assert.deepEqual(chest,{porkchop:1,beef:6,cooked_porkchop:0,leather:1})
  assert.equal(bot.closed,1)
})
test('anything but food is refused before the chest is opened', async () => {
  for (const change of [{wanted:['leather']},{wanted:[]},{wanted:['beef','cobblestone']},{limit:17},{limit:0},{limit:1.5}]) {
    const {bot,plan} = setup({chest:{beef:9}})
    await assert.rejects(take(bot,{...plan,...change},signal),/invalid-command/)
    assert.equal(bot.opened,0)
  }
})
test('a hidden, covered or missing chest is not opened', async () => {
  for (const [options,position,reason] of [[{wall:true},[2,64,0],/chest-blocked/],[{lid:true},[2,64,0],/chest-blocked/],[{},[3,64,0],/chest-changed/]]) {
    const {bot,plan} = setup(options)
    await assert.rejects(take(bot,{...plan,position},signal),reason)
    assert.equal(bot.opened,0)
  }
})
test('the chest is closed when taking fails', async () => {
  const {bot,plan} = setup({chest:{beef:2}})
  const open = bot.openContainer
  bot.openContainer = async () => ({...await open(),withdraw:async () => { throw Error('full') }})
  await assert.rejects(take(bot,plan,signal))
  assert.equal(bot.closed,1)
})
test('only containers in sight are reported', () => {
  assert.deepEqual(containers(setup().bot),[[2,64,0]])
  assert.deepEqual(containers(setup({wall:true}).bot),[])
})
test('eating is confirmed by hunger and inventory', async () => {
  const {bot,held} = setup({stock:{beef:2}})
  assert.equal(await eat(bot,{item:'beef'},signal),'beef')
  assert.deepEqual([held.beef,bot.food],[1,13])
  assert.equal(bot.heldItem,null) // He does not walk about with the rest in his hand.
  bot.consume = async () => {}
  await assert.rejects(eat(bot,{item:'beef'},signal),/eat-blocked/)
  await assert.rejects(eat(bot,{item:'dirt'},signal),/invalid-command/)
  await assert.rejects(eat(setup({stock:{beef:1},food:20}).bot,{item:'beef'},signal),/eat-blocked/)
})

test('a chest under another one opens, and one under stone does not', async () => {
  const Block = require('prismarine-block')('1.21.1')
  for (const [name,opens] of [['chest',true],['oak_stairs',true],['oak_wall_sign',true],['stone',false],['hay_block',false]]) {
    const {bot,plan} = setup({chest:{beef:9}}), read = bot.blockAt
    bot.blockAt = (p,...rest) => p.x === plan.position[0] && p.y === plan.position[1]+1 && p.z === plan.position[2] ?
      Object.assign(Block.fromStateId(registry.blocksByName[name].defaultState,0),{position:p}) : read(p,...rest)
    const tried = look(bot,{position:plan.position},signal,{})
    await (opens ? tried : assert.rejects(tried,/chest-blocked/,name))
  }
})
test('storing reports what fitted and closes the chest', async () => {
  const {bot,held,chest,plan} = setup({stock:{dirt:5,beef:2}})
  const open = bot.openContainer
  let room = 3
  bot.openContainer = async () => ({...await open(),deposit:async (id,_,n) => {
    const item = registry.items[id].name, fits = Math.min(n,room)
    held[item] -= fits; chest[item] = (chest[item] ?? 0)+fits; room -= fits
    if (fits < n) throw Error('full')
  }})
  assert.deepEqual(await store(bot,{position:plan.position,items:{dirt:5}},signal),{dirt:3})
  assert.deepEqual([held.dirt,held.beef,chest.dirt,bot.closed],[2,2,3,1])
  await assert.rejects(store(bot,{position:plan.position,items:{beef:3}},signal),/chest-blocked/)
  for (const items of [{},{beef:0},{nonsense:1},{beef:27*64+1}]) await assert.rejects(store(bot,{position:plan.position,items},signal),/invalid-command/)
})

test('withdrawing takes what is there and reports what is left', async () => {
  const {bot,held,chest,plan} = setup({stock:{}})
  Object.assign(chest,{dirt:3,beef:2})
  const report = {}
  assert.deepEqual(await withdraw(bot,{position:plan.position,items:{dirt:5}},signal,report),{dirt:3})
  assert.deepEqual([held.dirt,chest.beef],[3,2])
  assert.deepEqual(report.contents.blocks,[plan.position])
  assert.equal(report.contents.items.beef,2)
  for (const items of [{},{beef:0},{nonsense:1},{beef:27*64+1}]) await assert.rejects(withdraw(bot,{position:plan.position,items},signal),/invalid-command/)
})
test('a full bag can be emptied, but nothing more goes in', async () => {
  const {bot,held,chest,plan} = setup({chest:{beef:9},stock:{dirt:64},room:0})
  await look(bot,{position:plan.position},signal,{})
  await assert.rejects(withdraw(bot,{position:plan.position,items:{beef:1}},signal),/chest-blocked/)
  assert.deepEqual(await store(bot,{position:plan.position,items:{dirt:64}},signal),{dirt:64})
  assert.deepEqual([held.dirt,chest],[0,{beef:9,dirt:64}])
})

test('worn tools leave the chest first, enchanted ones last, and no more than needed', async () => {
  const id = registry.itemsByName.stone_pickaxe.id, enchanted = [{name:'mending',lvl:1}]
  const run = async (plan,tools,free=9) => {
    const {bot} = setup({chest:{}}), taken = [], report = {}
    const list = tools.map(([durabilityUsed,enchants=[]],slot) => ({name:'stone_pickaxe',type:id,count:1,slot,maxDurability:131,durabilityUsed,enchants}))
    bot.inventory.emptySlotCount = () => free-taken.length
    bot.openContainer = async () => ({containerItems:() => list.filter(i => !taken.includes(i.slot)),inventoryStart:27,inventoryEnd:63})
    bot.transfer = async o => { assert.equal(o.sourceEnd,o.sourceStart+1); taken.push(o.sourceStart) }
    const got = await withdraw(bot,{position:[2,64,0],...plan},signal,report)
    return [taken,got.stone_pickaxe,report.uses?.stone_pickaxe]
  }
  const chest = [[0],[129],[0],[100],[129,enchanted]]
  assert.deepEqual(await run({items:{stone_pickaxe:5},uses:{stone_pickaxe:130}},chest),[[1,3,0],3,164])
  assert.deepEqual(await run({items:{stone_pickaxe:2},uses:{stone_pickaxe:130}},chest),[[1,3],2,33])
  assert.deepEqual(await run({items:{stone_pickaxe:5}},chest),[[1,3,0,2,4],5,undefined])
  assert.deepEqual(await run({items:{stone_pickaxe:5}},chest,3),[[1,3],2,undefined])
  await assert.rejects(run({items:{stone_pickaxe:1},uses:{stone_pickaxe:0}},chest),/invalid-command/)
})
test('a chest joins a single one from its front, whichever way that faces', () => {
  const {joins} = require('./station.cjs'), Block = require('prismarine-block')('1.21.1')
  const lay = (name,at,props) => { const b = props ? Block.fromProperties(name,props,0) : Block.fromStateId(registry.blocksByName[name].defaultState,0); b.position = at; return b }
  const world = (facing,type,wall) => ({entities:{},entity:{position:new Vec3(.5,64,.5)},blockAt:p => {
    const at = p.floored()
    if (at.equals(new Vec3(5,64,5))) return lay('chest',at,{facing,type,waterlogged:false})
    return lay(at.y < 64 || wall?.(at) ? 'stone' : 'air',at)
  }})
  for (const [facing,x,z] of [['north',0,-1],['south',0,1],['west',-1,0],['east',1,0]]) {
    const found = joins(world(facing,'single'),[[5,64,5]])
    assert.equal(found.length,2)
    for (const {spot,stand} of found) {
      assert.deepEqual([stand[0]-spot[0],stand[2]-spot[2]],[x,z]) // In front, so that it faces him.
      assert.equal(Math.abs((spot[0]-5)*x+(spot[2]-5)*z),0) // Beside the first one, not in front of it.
      assert.equal(Math.abs(spot[0]-5)+Math.abs(spot[2]-5),1)
    }
  }
  assert.deepEqual(joins(world('north','left'),[[5,64,5]]),[]) // That one is double already.
  assert.deepEqual(joins(world('north','single',at => at.x === 4 || at.x === 6),[[5,64,5]]),[]) // No room beside it.
})
test('a spot for a double chest has room for both halves, and no other chest beside it', () => {
  const {lots} = require('./station.cjs'), Block = require('prismarine-block')('1.21.1'), {Vec3} = require('vec3'), data = require('minecraft-data')('1.21.1')
  const world = (cell=() => null) => ({entities:{},entity:{position:new Vec3(.5,64,.5),onGround:true},blockAt:p => {
    const q = p.floored(), b = Block.fromStateId(data.blocksByName[cell(q.x,q.y,q.z) ?? (q.y < 64 ? 'stone' : 'air')].defaultState,0)
    b.position = q
    return b
  }})
  const [{spot,stand,facing}] = lots(world(),2)
  assert.deepEqual(stand,[0,64,0]) // The nearest one is where he stands.
  assert.deepEqual({north:[0,1],south:[0,-1],west:[1,0],east:[-1,0]}[facing],[spot[0],spot[2]]) // It faces him.
  assert.deepEqual(lots(world((x,y,z) => y >= 64 && (x !== 0 && z !== 0) ? 'stone' : null),4),[]) // Only one block wide.
  const beside = (all,x,z) => all.filter(({spot:s}) => Math.abs(s[0]-x)+Math.abs(s[2]-z) < 2)
  assert.equal(beside(lots(world(),4),2,0).length > 0,true)
  for (const thing of ['chest','pumpkin_stem']) {
    const found = lots(world((x,y,z) => y === 64 && x === 2 && z === 0 ? thing : null),4)
    assert.equal(found.length > 0,true)
    assert.deepEqual(beside(found,2,0),[]) // Nor where a pumpkin would grow.
  }
})
test('only an empty chest without a sign is taken away', async () => {
  const at = new Vec3(2,64,0)
  const ready = (options,extra=()=>null) => {
    const {bot} = setup(options), blockAt = bot.blockAt
    let gone = false
    bot.dug = 0
    bot.blockAt = p => { const f = p.floored(), name = extra(f) ?? (gone && f.equals(at) ? 'air' : blockAt(p).name); return {...blockAt(p),name,getProperties:() => ({facing:'east'})} }
    bot.dig = async () => { bot.dug++; gone = true }
    return bot
  }
  const bot = ready()
  assert.deepEqual(await unplace(bot,{position:[2,64,0]},signal),[[2,64,0]])
  for (const [options,extra] of [[{chest:{egg:1}}],[{room:1}],[{},p => p.equals(at.offset(1,0,0)) ? 'oak_wall_sign' : null],[{},p => p.equals(at.offset(0,1,0)) ? 'chest' : null]]) {
    const other = ready(options,extra)
    await assert.rejects(unplace(other,{position:[2,64,0]},signal),/chest-blocked/)
    assert.equal(other.dug,0)
  }
  // Told so, he takes the sign down with it, but not a chest with another one on it.
  assert.deepEqual(await unplace(ready({},p => p.equals(at.offset(1,0,0)) ? 'oak_wall_sign' : p.equals(at.offset(0,-1,0)) ? 'chest' : null),{position:[2,64,0],signed:true},signal),[[2,64,0]])
  await assert.rejects(unplace(ready({},p => p.equals(at.offset(0,1,0)) ? 'chest' : null),{position:[2,64,0],signed:true},signal),/chest-blocked/)
})
