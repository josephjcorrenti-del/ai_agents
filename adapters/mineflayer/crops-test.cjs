'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {Vec3} = require('vec3')
const {fields, tend} = require('./crops.cjs')
const signal = new AbortController().signal

// Blocks are written as a name with an optional age.
function setup(blocks, stock={}, hidden=false) {
  const items = Object.entries(stock).map(([name,count]) => ({name,count}))
  const bot = {health:20,game:{dimension:'overworld',gameMode:'survival'},entities:{},entity:{position:new Vec3(.5,64,.5),eyeHeight:1.62,onGround:true},
    blockAt(p) { const [name,age] = (blocks[[p.x,p.y,p.z].join()] ?? 'air').split(':'); return {name,position:p,getProperties:() => ({age,facing:age})} },
    world:{raycast:() => hidden ? {} : null},inventory:{items:() => items.filter(i => i.count)},dug:[],
    lookAt:async () => {},waitForTicks:async () => {},equip:async item => { bot.heldItem = item },
    dig:async b => { bot.dug.push(b.position.toArray()); blocks[b.position.toArray().join()] = 'air'
      if (b.name === 'wheat') (items.find(i => i.name === 'wheat_seeds') ?? items[items.push({name:'wheat_seeds',count:0})-1]).count++ },
    placeBlock:async (b,face) => { bot.heldItem.count--; blocks[b.position.plus(face).toArray().join()] = bot.heldItem.name === 'wheat_seeds' ? 'wheat:0' : bot.heldItem.name.replace('seeds','stem') }}
  return bot
}
const plot = plants => Object.fromEntries(plants.flatMap((plant,x) => [[`${x},63,1`,'farmland'],...(plant ? [[`${x},64,1`,plant]] : [])]))
const cane = (x,height) => Object.fromEntries([...Array(height)].map((_,n) => [`${x},${64+n},1`,'sugar_cane']))

test('tells ripe, growing and bare places apart', () => {
  const seen = fields(setup(plot(['wheat:7','wheat:3',null,'stone','carrots:7'])))
  assert.deepEqual(seen.fields,{wheat:{ripe:[[0,64,1]],growing:[[1,64,1]]},carrot:{ripe:[[4,64,1]],growing:[]}})
  assert.deepEqual(seen.bare,{farmland:[[2,64,1]]})
  assert.deepEqual(fields(setup({...cane(0,1),...cane(2,3)})).fields,{sugar_cane:{ripe:[[2,65,1]],growing:[[0,64,1]]}})
  assert.deepEqual(fields(setup(plot(['wheat:7']),{},true)).fields,{})
})
test('sees what was trampled inside a field, not the ground around it or beside a stem', () => {
  const field = change => { const all = {}
    for (let x=0;x<5;x++) for (let z=1;z<6;z++) { all[`${x},63,${z}`] = 'farmland'; all[`${x},64,${z}`] = 'wheat:3' }
    for (let x=-1;x<6;x++) all[`${x},63,0`] = 'grass_block'
    return {...all,'2,63,3':'water','2,64,3':'air','4,63,2':'dirt','4,64,2':'air',...change} }
  const seen = change => fields(setup(field(change))).trampled
  assert.deepEqual(seen({}),[[4,64,2]])
  assert.deepEqual(seen({'4,63,2':'dirt_path'}),[])
  assert.deepEqual(seen({'4,64,2':'chest'}),[])
  assert.deepEqual(seen({'2,63,3':'farmland'}),[]) // Dry, so it would only turn back.
  assert.deepEqual(seen({'4,64,3':'pumpkin_stem:3'}),[])
  assert.deepEqual(seen({'1,63,2':'dirt','1,63,4':'dirt','3,63,4':'dirt'}),[]) // Too little of it is left to know its shape.
})
test('cuts only what is ripe and plants again', async () => {
  const blocks = plot(['wheat:7','wheat:3',null]), bot = setup(blocks,{wheat_seeds:1})
  assert.deepEqual(await tend(bot,{crop:'wheat',targets:[[0,64,1],[1,64,1],[2,64,1]]},signal),{cut:1,planted:2,seeds:0})
  assert.deepEqual([bot.dug,blocks['0,64,1'],blocks['1,64,1'],blocks['2,64,1']],[[[0,64,1]],'wheat:0','wheat:3','wheat:0'])
})
test('leaves the foot of the sugar cane standing', async () => {
  const bot = setup(cane(1,3))
  await tend(bot,{crop:'sugar_cane',targets:[[1,64,1],[1,65,1],[1,66,1]]},signal)
  assert.deepEqual(bot.dug[0],[1,65,1])
  assert.ok(!bot.dug.some(p => p[1] === 64))
})
test('does nothing out of reach, for an unknown crop or when called away', async () => {
  const far = setup({'9,63,1':'farmland','9,64,1':'wheat:7'})
  assert.equal((await tend(far,{crop:'wheat',targets:[[9,64,1]]},signal)).cut,0)
  await assert.rejects(tend(far,{crop:'stone',targets:[[9,64,1]]},signal),/invalid-command/)
  assert.equal((await tend(setup(plot(['wheat:7'])),{crop:'wheat',targets:[[0,64,1]]},signal,() => true)).cut,0)
  const bot = setup(plot(['wheat:7'])); bot.health = 20
  bot.lookAt = async () => { bot.health = 10 }
  await assert.rejects(tend(bot,{crop:'wheat',targets:[[0,64,1],[0,64,1]]},signal),/health-dropped/)
})
test('takes a pumpkin from its stem, not one that was put there', () => {
  const patch = {'0,63,1':'farmland','0,64,1':'attached_pumpkin_stem:east','1,63,1':'dirt','1,64,1':'pumpkin','3,63,1':'farmland','3,64,1':'pumpkin_stem:3','8,63,1':'dirt','8,64,1':'pumpkin','4,63,2':'stone','4,64,2':'pumpkin'}
  const seen = fields(setup({...patch,'4,63,1':'farmland'}))
  assert.deepEqual(seen.fields,{pumpkin:{ripe:[[1,64,1]],growing:[[3,64,1]]}})
  assert.deepEqual(seen.bare,{}) // The ground beside a stem is for its fruit.
})
test('a pumpkin patch keeps its pattern when half of it was trampled', () => {
  const patch = {'3,63,4':'water'}
  for (let x=0;x<7;x++) for (let z=1;z<8;z++) if (x+z !== 7 || x !== 3) {
    const stem = (x+z)%2 === 0
    patch[`${x},63,${z}`] = stem && x < 4 ? 'farmland' : 'grass_block'
    if (stem && x < 4) patch[`${x},64,${z}`] = 'pumpkin_stem:7'
  }
  Object.assign(patch,{'5,64,4':'pumpkin','6,64,3':'pumpkin'})
  const seen = fields(setup(patch)), at = p => p.join()
  assert.deepEqual(seen.fields.pumpkin.ripe.map(at).sort(),['5,64,4','6,64,3'])
  assert.deepEqual(seen.trampled.map(at).sort(),['4,64,2','4,64,4','4,64,6','5,64,1','5,64,3','5,64,5','5,64,7','6,64,2','6,64,4','6,64,6'].sort())
  assert.ok(seen.patches.pumpkin.length > seen.trampled.length)
  assert.deepEqual(fields(setup({...patch,'0,64,1':'pumpkin_stem:7'})).trampled,[]) // No pattern, so nobody knows.
})
test('plants a stem only where fruit has room', async () => {
  const bot = setup(plot([null,null,null]),{pumpkin_seeds:3})
  assert.equal((await tend(bot,{crop:'pumpkin',targets:[[0,64,1],[1,64,1],[2,64,1]]},signal)).planted,2)
  const lone = setup({'0,63,1':'farmland'},{pumpkin_seeds:3})
  assert.equal((await tend(lone,{crop:'pumpkin',targets:[[0,64,1]]},signal)).planted,0)
})
