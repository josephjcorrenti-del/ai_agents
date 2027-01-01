'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {Vec3} = require('vec3')
const {barriers,buried,unbury,light,firm,niche,brackets,soft,spade,objection,around,open,tread,delve,shed,choose} = require('./mine.cjs')
const empty = n => ['air','water','lava','wall_torch'].includes(n)
// A tunnel two blocks high from x 0 to 4 in solid stone.
function world(changed={}) {
  const base = {}
  for (let x=0;x<5;x++) for (const y of [10,11]) base[`${x},${y},0`] = 'air'
  const names = {...base,...changed}
  const blockAt = p => {
    const name = names[p.toArray().join()] ?? 'stone'
    if (name === 'unloaded') return null
    return {name,position:p,boundingBox:empty(name) ? 'empty' : 'block',shapes:empty(name) ? [] : [[0,0,0,1,1,1]]}
  }
  return {blockAt,entity:{position:new Vec3(4.5,10,.5),onGround:true},game:{dimension:'overworld',gameMode:'survival'},
    inventory:{items:() => [],emptySlotCount:() => 5}}
}
const judge = (changed,at=[5,10,0]) => { const bot = world(changed); return objection(bot,new Vec3(...at),around(bot)) }

test('rock goes only when nothing dangerous lies behind it', () => {
  assert.equal(judge({}),null)
  for (const [at,name,why] of [['6,10,0','lava','lava'],['5,10,1','water','water'],['5,9,0','lava','lava'],['6,10,0','air','cave'],
    ['5,11,0','gravel','falls'],['5,10,0','oak_planks','strange'],['5,10,0','chest','strange'],['5,10,-1','unloaded','unknown'],['6,10,0','magma_block','hazard']])
    assert.equal(judge({[at]:name}),why,name)
})
test('a floor someone can walk on stays', () => {
  // Beside the tunnel lie steps down to it, so somebody may come along here. A mere hole in the wall is another matter.
  const steps = Object.fromEntries([...Array(9).keys()].flatMap(n => [0,1,2].map(h => [`${5+n},${11+h},0`,'air'])))
  assert.equal(judge(steps),'floor')
  assert.equal(judge({'5,11,0':'air','5,12,0':'air'}),null)
  assert.equal(judge({},[2,9,0]),'floor')
})
test('the way includes stairs that can be climbed back, but no holes and no water', () => {
  const steps = {}
  for (let n=1;n<4;n++) for (let h=0;h<4;h++) steps[`${4+n},${10-n+h},0`] = 'air'
  const reached = open(world(steps)).map(p => p.toArray().join())
  assert(reached.includes('7,7,0') && reached.includes('0,10,0'))
  assert(!open(world({'5,10,0':'air','5,11,0':'air','5,9,0':'air','5,8,0':'air'})).some(p => p.x === 5))
  assert(!open(world({'5,10,0':'water','5,11,0':'air'})).some(p => p.x === 5))
})
test('a step under a low ceiling is no way up', () => {
  // Both ends can be walked on, and a longer way with more room connects them. Only the step itself is too low.
  const step = {'5,11,0':'air','5,12,0':'air'}, places = [new Vec3(4,10,0),new Vec3(5,11,0)]
  assert.deepEqual(barriers(world(step),places),[[[4,10,0],[5,11,0]]])
  assert.deepEqual(barriers(world({...step,'4,12,0':'air'}),places),[])
})
test('bad plans are refused before he moves', async () => {
  const bot = world(), signal = new AbortController().signal
  for (const path of [[[4,10,0]],[[4,10,0],[2,10,0]],[[4,10,0],[5,12,0]],null]) await assert.rejects(tread(bot,{path},signal),/invalid-command/)
  await assert.rejects(tread(bot,{path:[[0,10,0],[1,10,0]]},signal),/start-mismatch/)
  for (const plan of [{},{cells:[[5,10,0]],ores:[[5,11,0]]},{cells:Array(9).fill([5,10,0])}]) await assert.rejects(delve(bot,plan,signal),/invalid-command/)
  await assert.rejects(shed(bot,{items:{raw_iron:3}},signal),/invalid-command/)
})
test('a torch goes on the side wall, never first on the rock that is dug next', () => {
  // The tunnel runs east, and the rock ahead of x 4 goes next.
  const faces = brackets(world(),new Vec3(4,10,0)).map(([,f]) => f.toArray().join())
  assert.deepEqual(new Set(faces.slice(0,2)),new Set(['0,0,1','0,0,-1']))
  assert.deepEqual(faces.slice(2),['0,1,0','-1,0,0'])
  assert(!brackets(world({'4,11,1':'iron_ore'}),new Vec3(4,10,0)).some(([,f]) => f.toArray().join() === '0,0,-1'))
})
test('the diamond pickaxe digs everything until it is due for mending, then the stone one goes on', () => {
  const pick = (name,maxDurability,left) => ({name,count:1,maxDurability,durabilityUsed:maxDurability-left})
  const stone = pick('stone_pickaxe',131,90), iron = pick('iron_pickaxe',250,250)
  assert.equal(choose([stone,iron,pick('diamond_pickaxe',1561,900)]).name,'diamond_pickaxe')
  assert.equal(choose([stone,iron,pick('diamond_pickaxe',1561,100)]).name,'stone_pickaxe')
  assert.equal(choose([iron]).name,'iron_pickaxe')
  assert.equal(choose([]),undefined)
})
test('soft ground is dug with a shovel or by hand, never with a pickaxe', async () => {
  const bag = (...names) => names.map(([name,maxDurability],slot) => ({name,maxDurability,durabilityUsed:0,slot}))
  const held = async (items,heldItem=items[0]) => {
    const bot = {inventory:{items:() => items},heldItem,equip:async i => { bot.heldItem = i },unequip:async () => { bot.heldItem = null }}
    await spade(bot)
    return bot.heldItem?.name
  }
  const pick = ['diamond_pickaxe',1561]
  assert.equal(await held(bag(pick,['iron_shovel',250],['stone_shovel',131],['torch'])),'stone_shovel')
  assert.equal(await held(bag(pick,['torch'])),'torch')
  assert.equal(await held(bag(pick)),undefined)
  // Cheap tools are used until they break. A diamond one is put aside while it can still be mended.
  const worn = (name,max,left) => ({name,maxDurability:max,durabilityUsed:max-left,slot:name.length})
  assert.equal(await held([worn('stone_shovel',131,1)]),'stone_shovel')
  assert.equal(await held([worn('diamond_shovel',1561,101)]),'diamond_shovel')
  assert.equal(await held([worn('diamond_shovel',1561,100)],null),undefined)
  assert(soft({material:'mineable/shovel'}) && !soft({material:'mineable/pickaxe'}))
})
test('stations in the mine stand on rock beside him, and never under the open sky', () => {
  const at = new Vec3(3,10,0)
  assert.equal(niche(world(),at),true)
  assert.equal(niche(world({'3,9,0':'gravel'}),at),true)
  assert.equal(niche(world({'3,9,0':'gravel','3,8,0':'air'}),at),false)
  assert.equal(niche(world({'3,10,0':'torch'}),at),false)
  assert.equal(niche(world(),new Vec3(2,10,0)),false)
  const open = {}; for (let y=12;y<60;y++) open[`4,${y},0`] = 'air'
  assert.equal(niche(world(open),at),false)
})
test('gravel above the way may go when nothing dangerous lies around the whole heap', () => {
  const heap = {'5,11,0':'gravel','5,12,0':'gravel','5,13,0':'sand'}
  const clear = changed => { const bot = world({...heap,...changed}); return objection(bot,new Vec3(5,11,0),around(bot),true) }
  assert.equal(clear({}),null)
  for (const [at,name,why] of [['5,14,0','water','water'],['6,13,0','lava','lava'],['5,13,1','air','cave'],['5,14,0','air','cave']]) assert.equal(clear({[at]:name}),why,name)
  assert.equal(clear(Object.fromEntries(Array.from({length:14},(_,n) => [`5,${12+n},0`,'gravel']))),'falls')
  // Not for ore: what comes down would lie in his way.
  assert.equal(judge(heap),'falls')
})
test('gravel is a floor only when it lies on something firm', () => {
  assert.equal(firm(world({'5,9,0':'gravel'}),new Vec3(5,9,0)),true)
  for (const name of ['air','water','lava']) assert.equal(firm(world({'5,9,0':'gravel','5,8,0':name}),new Vec3(5,9,0)),false,name)
})
test('under gravel he digs himself free from the head down, until nothing follows', async () => {
  const names = {'4,10,0':'gravel','4,11,0':'gravel'}, base = world(), dug = []
  let more = 3
  const live = {...base,heldItem:null,waitForTicks:async () => {},unequip:async () => {}}
  live.blockAt = p => { const name = names[p.toArray().join()] ?? base.blockAt(p).name; return {name,position:p,boundingBox:name === 'air' ? 'empty' : 'block',shapes:name === 'air' ? [] : [[0,0,0,1,1,1]]} }
  live.dig = async b => { dug.push(b.position.y); names[b.position.toArray().join()] = b.position.y === 11 && more-- > 0 ? 'gravel' : 'air' }
  assert.equal(buried(live),true)
  assert.equal(await unbury(live,new AbortController().signal),5)
  assert.deepEqual(dug,[11,11,11,11,10])
  assert.equal(buried(live),false)
  assert.equal(await unbury(live,new AbortController().signal),0)
})
test('ore up in the corner of a tunnel is hit from below', async () => {
  const names = {'4,12,1':'iron_ore'}, base = world(names), eye = () => base.entity.position.offset(0,1.62,0)
  let aim = null
  const pick = {name:'stone_pickaxe',maxDurability:131,durabilityUsed:0,slot:1}, gone = new Set(), dug = []
  const bot = {...base,heldItem:pick,inventory:{items:() => [pick],emptySlotCount:() => 5},canDigBlock:() => true,
    blockAt:p => gone.has(p.toString()) ? {name:'air',position:p,boundingBox:'empty',shapes:[]} : {...base.blockAt(p),canHarvest:() => true},
    lookAt:async p => { aim = p }, on() {}, off() {}, stopDigging() {}, clearControlStates() {},
    setControlState() {}, look:async () => {}, waitForTicks:async () => {}, dig:async b => { gone.add(b.position.toString()); dug.push(b.name) }}
  // A plain walk along the line of sight.
  bot.world = {raycast:(from,way,far) => { for (let d=0;d<far;d+=.005) { const p = from.plus(way.scaled(d)); if (bot.blockAt(p.floored()).boundingBox === 'block') return {position:p.floored()} } return null }}
  bot.blockAtCursor = far => bot.world.raycast(eye(),aim.minus(eye()).normalize(),far)
  const result = await delve(bot,{ores:[[4,12,1]]},new AbortController().signal)
  assert.deepEqual([result.taken,dug],[[[4,12,1]],['stone','iron_ore']])
})

// He stands at x 3 and looks for himself. Steps in and out of a hole are left to the simulated world.
function digger(changed, bag=['cobblestone']) {
  const names = {...changed}, base = world(), dug = [], placed = []
  const items = [{name:'stone_pickaxe',maxDurability:131,durabilityUsed:0,slot:1,count:1},...bag.map((name,n) => ({name,slot:n+2,count:9}))]
  let aim = null
  const bot = {...base,entity:{...base.entity,position:new Vec3(3.5,10,.5)},heldItem:null,inventory:{items:() => items,emptySlotCount:() => 5},canDigBlock:() => true,
    blockAt:p => { const name = names[p.toArray().join()] ?? base.blockAt(p).name, none = empty(name); return {name,position:p,boundingBox:none ? 'empty' : 'block',shapes:none ? [] : [[0,0,0,1,1,1]],canHarvest:() => true} },
    equip:async i => { bot.heldItem = i },unequip:async () => { bot.heldItem = null },lookAt:async p => { aim = p },look:async () => {},on() {},off() {},stopDigging() {},clearControlStates() {},setControlState() {},waitForTicks:async () => {},
    dig:async b => { names[b.position.toArray().join()] = 'air'; dug.push(b.name) },
    placeBlock:async (b,face) => { const p = b.position.plus(face); names[p.toArray().join()] = bot.heldItem.name; placed.push(p.toArray().join()) }}
  bot.world = {raycast:(from,way,far) => { for (let d=0;d<far;d+=.005) { const p = from.plus(way.scaled(d)); if (bot.blockAt(p.floored()).boundingBox === 'block') return {position:p.floored()} } return null }}
  bot.blockAtCursor = far => bot.world.raycast(bot.entity.position.offset(0,1.62,0),aim.minus(bot.entity.position.offset(0,1.62,0)).normalize(),far)
  return {bot,dug,placed,names}
}
const lift = async (changed,at,bag) => { const d = digger(changed,bag); return {...d,...await delve(d.bot,{ores:[at]},new AbortController().signal)} }
test('ore in the floor beside him goes, and rubble takes its place', async () => {
  const {taken,dug,placed,names,open:left} = await lift({'2,9,0':'coal_ore'},[2,9,0])
  assert.deepEqual([taken,dug,placed,names['2,9,0'],left],[[[2,9,0]],['coal_ore'],['2,9,0'],'cobblestone',undefined])
})
test('ore in the next step up goes, and rubble takes its place', async () => {
  const {taken,names} = await lift({'4,10,0':'copper_ore','4,12,0':'air','5,11,0':'stone','4,11,0':'air','3,12,0':'air'},[4,10,0])
  assert.deepEqual([taken,names['4,10,0']],[[[4,10,0]],'cobblestone'])
})
test('ore in the floor stays when the hole could not be closed or something lies behind it', async () => {
  for (const [changed,at,why,bag] of [[{},[2,9,0],'floor',[]],[{},[2,9,0],'floor',['gravel']],[{'2,10,0':'wall_torch'},[2,9,0],'floor'],
    [{'2,8,0':'water'},[2,9,0],'water'],[{'2,8,0':'air'},[2,9,0],'cave'],[{},[3,9,0],'hidden']]) {
    const {dug,why:said} = await lift({[at.join()]:'coal_ore',...changed},at,bag)
    assert.deepEqual([dug,said],[[],why],JSON.stringify([changed,at,bag]))
  }
  assert.deepEqual((await lift({},[2,9,0])).dug,[]) // Mere rock.
})
test('a hole he could not close is reported', async () => {
  const d = digger({'2,9,0':'coal_ore'})
  d.bot.placeBlock = async () => { throw Error('refused') }
  assert.deepEqual((await delve(d.bot,{ores:[[2,9,0]]},new AbortController().signal)).open,[[2,9,0]])
})
test('the light level falls by one with every block and does not pass through rock', () => {
  const second = Object.fromEntries([0,1,2,3,4].flatMap(x => [10,11].map(y => [`${x},${y},2`,'air'])))
  const bot = world({'0,11,0':'wall_torch',...second})
  bot.registry = require('minecraft-data')('1.21.1')
  assert.deepEqual([[0,11,0],[0,10,0],[4,10,0],[0,11,2]].map(p => light(bot,new Vec3(...p))),[14,13,9,0])
})

test('after his pickaxe has broken he waits until he knows, and takes the next', async () => {
  const {bot,names} = digger({}), items = bot.inventory.items(), used = []
  items[0].durabilityUsed = 130
  items.push({name:'stone_pickaxe',maxDurability:131,durabilityUsed:0,slot:9,count:1})
  let ticks = 0, broken = null
  bot.dig = async b => { used.push(bot.heldItem.slot); names[b.position.toArray().join()] = 'air'; if (bot.heldItem.slot === 1) { broken = bot.heldItem; ticks = 0 } }
  bot.waitForTicks = async n => { ticks += n; if (broken && ticks >= 3 && items.includes(broken)) { items.splice(items.indexOf(broken),1); bot.heldItem = null } }
  names['2,12,0'] = names['3,12,0'] = 'coal_ore'
  await delve(bot,{ores:[[2,12,0],[3,12,0]]},new AbortController().signal)
  assert.deepEqual(used,[1,9])
})

test('with a breach he may open a cave, but not water or lava', () => {
  const open = (changed,breach) => { const bot = world(changed); return objection(bot,new Vec3(5,10,0),around(bot),true,false,breach) }
  assert.equal(open({'6,10,0':'air'},false),'cave')
  assert.equal(open({'6,10,0':'air'},true),null)
  assert.equal(open({'6,10,0':'air','5,10,1':'lava'},true),'lava')
})
test('ore whose drop would fall into a cave stays', async () => {
  const taken = async changed => { const d = digger({'2,10,1':'air',...changed}); return delve(d.bot,{ores:[[3,11,1]],breach:true},new AbortController().signal) }
  assert.deepEqual((await taken({'3,11,1':'coal_ore','3,10,1':'air','3,9,1':'air'})).why,undefined)
  assert.equal((await taken({'3,11,1':'diamond_ore','3,11,2':'air'})).why,'cave')
  assert.deepEqual((await taken({'3,11,1':'coal_ore','3,11,2':'air'})).taken,[[3,11,1]])
})
test('stairs go down one block at a step, and nothing further', async () => {
  const d = digger({})
  await assert.rejects(delve(d.bot,{cells:[[4,8,0]]},new AbortController().signal),/invalid-command/)
  const lava = digger({'6,9,0':'lava'})
  lava.bot.entity.position = new Vec3(4.5,10,.5)
  const {steps,why} = await delve(lava.bot,{cells:[[5,9,0]]},new AbortController().signal)
  assert.deepEqual([steps,why,lava.dug],[0,'lava',[]])
})
