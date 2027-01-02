'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const {Vec3} = require('vec3')

// The Nether of the simulator: rock, a cave with the portal at its edge, lava in the floor and behind part of the ore.
const folder = fs.mkdtempSync(path.join(os.tmpdir(),'nether-')), vein = {}
for (let x=3;x<7;x++) for (const y of [70,71]) vein[`${x},${y},10`] = 'nether_quartz_ore'
const nether = {gate:[0,70,0],rooms:[[-4,70,1,8,74,9],[-4,60,4,-2,69,6]],blocks:{...vein,'7,70,10':'lava','7,70,11':'lava','2,69,5':'lava','3,69,5':'lava','0,69,1':'magma_block'}}
const gate = Object.fromEntries([0,1].flatMap(x => [64,65,66].map(y => [`${x},${y},3`,'nether_portal'])))
fs.writeFileSync(path.join(folder,'world.json'),JSON.stringify({start:[.5,64,1.5],nether,blocks:gate,stock:{diamond_pickaxe:1,cobblestone:20,iron_boots:1,golden_boots:1}}))
process.argv[2] = folder
const {createBot,spec} = require('./world-sim.cjs')
const nets = require('./nether.cjs'), {wear} = require('./wear.cjs')
const bot = createBot({username:'fixture'}), signal = new AbortController().signal
const spawned = new Promise(done => bot.once('spawn',done))
const here = () => bot.entity.position.offset(0,.07,0).floored().toArray()
const count = name => bot.inventory.items().filter(i => i.name === name).reduce((n,i) => n+i.count,0)
test.after(() => { bot.quit(); fs.rmSync(path.join(folder,'world.json')); fs.rmdirSync(folder) })

test('gold goes on for the Nether, and comes off for anything better', async () => {
  await spawned; await bot.waitForTicks(10)
  assert.deepEqual(await wear(bot,signal),['iron_boots'])
  assert.deepEqual(await wear(bot,signal,true),['golden_boots'])
  assert.deepEqual(await wear(bot,signal,true),['golden_boots'])
  assert.deepEqual(await wear(bot,signal),['iron_boots'])
})

test('goes through the portal, digs what is safe and comes back', async () => {
  await assert.rejects(nets.pass(bot,{gate:[0,64,3]},signal),/start-mismatch/) // Not beside it.
  await assert.rejects(nets.bore(bot,{path:[[0,64,1],[0,64,2]]},signal),/start-mismatch/) // Only over there.
  bot.entity.position.update(new Vec3(.5,64,2.5)); await bot.waitForTicks(5)
  const there = await nets.pass(bot,{gate:[0,64,3]},signal)
  assert.deepEqual([there.through,there.world,there.gate],[true,'the_nether',[0,70,0]])
  for (let i=0;i<20 && count('quartz') < 5;i++) {
    const seen = nets.scout(bot,{ore:'nether_quartz_ore'})
    if (!seen.way) break
    const see = nets.view(bot)
    for (const [x,y,z] of seen.way.slice(1)) {
      const hot = [-1,0,1].flatMap(a => [-1,0,1].flatMap(c => [-1,0,1,2].map(b => see(x+a,y+b,z+c).hot))).some(Boolean)
      assert.ok(!hot,`lava beside ${[x,y,z]}`)
    }
    if (seen.way.length > 1) assert.equal((await nets.bore(bot,{path:seen.way},signal)).steps,seen.way.length-1)
    await nets.pluck(bot,{target:seen.take},signal)
  }
  assert.equal(count('quartz'),5)
  assert.equal(bot.blockAt(new Vec3(6,70,10)).name,'nether_quartz_ore') // Lava is behind it.
  await assert.rejects(nets.pluck(bot,{target:[6,70,10]},signal),/unsafe-target/)
  assert.deepEqual([bot.health,spec.burnt,spec.fell],[20,undefined,undefined])
  const way = nets.scout(bot,{ore:'nether_quartz_ore',back:there.gate}).way
  assert.equal((await nets.bore(bot,{path:way},signal)).steps,way.length-1)
  const home = await nets.pass(bot,{gate:there.gate},signal)
  assert.deepEqual([home.through,home.world],[true,'overworld'])
  assert.notEqual(bot.blockAt(new Vec3(...here())).name,'nether_portal') // He stands beside it.
})
