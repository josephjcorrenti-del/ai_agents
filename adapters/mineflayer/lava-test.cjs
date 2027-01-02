'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const {Vec3} = require('vec3')

// The same small world as for whole orders, with the physics of the game.
const folder = fs.mkdtempSync(path.join(os.tmpdir(),'lava-'))
const blocks = {}
for (let x=4;x<12;x++) for (let z=-4;z<4;z++) { blocks[`${x},63,${z}`] = 'lava'; if (x > 6 && z > -2 && z < 2) blocks[`${x},62,${z}`] = 'lava' }
fs.writeFileSync(path.join(folder,'world.json'),JSON.stringify({start:[.5,64,.5],fluids:true,blocks,stock:{diamond_pickaxe:1,water_bucket:1,obsidian:10,cobblestone:1,flint_and_steel:1}}))
process.argv[2] = folder
const {createBot,spec} = require('./world-sim.cjs')
const lava = require('./lava.cjs'), portal = require('./portal.cjs'), {tread} = require('./mine.cjs')
const bot = createBot({username:'fixture'}), signal = new AbortController().signal
const spawned = new Promise(done => bot.once('spawn',done))
const go = async way => { for (let p=way;p.length > 1;p=p.slice(16)) await tread(bot,{path:p.slice(0,17)},signal) }
const count = name => bot.inventory.items().filter(i => i.name === name).reduce((n,i) => n+i.count,0)
test.after(() => { bot.quit(); fs.rmSync(path.join(folder,'world.json')); fs.rmdirSync(folder) })

test('makes obsidian, takes the water back and digs without touching lava', async () => {
  await spawned; await bot.waitForTicks(10)
  let seen = lava.works(bot)
  assert.equal(seen.digs.length,0)
  assert.ok(seen.still === 64 && seen.pours[0].gain >= 30)
  await assert.rejects(lava.quench(bot,{pour:[5,64,0]},signal),/unsafe-target/)
  await assert.rejects(lava.chip(bot,{target:[4,63,0]},signal),/unsafe-target/) // Still lava.
  await go(seen.pours[0].path)
  const done = await lava.quench(bot,{pour:seen.pours[0].pour},signal)
  assert.deepEqual([done.made,done.water],[seen.pours[0].gain,true])
  const before = count('obsidian')
  for (let i=0;i<4;i++) {
    seen = lava.works(bot)
    for (const dig of seen.digs) for (const [x,y,z] of [[1,0,0],[-1,0,0],[0,0,1],[0,0,-1],[0,-1,0]]) assert.notEqual(bot.blockAt(new Vec3(...dig.at).offset(x,y,z)).name,'lava')
    await go(seen.digs[0].path)
    await lava.chip(bot,{target:seen.digs[0].at},signal)
  }
  assert.equal(count('obsidian'),before+4)
  assert.deepEqual([bot.health,spec.burnt,spec.seeped],[20,undefined,undefined])
})

test('a portal needs level ground away from lava, and lights only when it is whole', async () => {
  const spots = portal.spots(bot)
  assert.ok(spots.length)
  const left = []
  for (let x=4;x<12;x++) for (let z=-4;z<4;z++) if (bot.blockAt(new Vec3(x,63,z)).name === 'lava') left.push([x,z])
  assert.ok(left.length > 0 && spots.every(s => left.every(([x,z]) => Math.max(Math.abs(s.base[0]-x),Math.abs(s.base[2]-z)) > 6)))
  const spot = spots[0], request = {base:spot.base,way:spot.way}
  const {frame,inside} = portal.plan(new Vec3(...spot.base),spot.way)
  assert.equal(new Set(frame.map(String)).size,10)
  await assert.rejects(portal.build(bot,request,signal),/start-mismatch/)
  const {open} = require('./mine.cjs')
  const from = new Map(), queue = [bot.entity.position.floored()], goal = new Vec3(...spot.stand).toString(), ways = open(bot,queue[0],2000).map(String)
  for (const p of queue) for (const [x,z] of [[1,0],[-1,0],[0,1],[0,-1]]) for (const y of [0,1,-1]) { const q = p.offset(x,y,z); if (ways.includes(q.toString()) && !from.has(q.toString()) && !q.equals(queue[0])) { from.set(q.toString(),p); queue.push(q) } }
  const way = []; for (let q=new Vec3(...spot.stand); q; q=from.get(q.toString())) way.unshift(q.toArray())
  assert.equal(new Vec3(...way.at(-1)).toString(),goal)
  await go(way)
  assert.deepEqual(await portal.light(bot,request,signal),{lit:false})
  assert.deepEqual(await portal.build(bot,request,signal),{missing:0})
  assert.deepEqual(await portal.build(bot,request,signal),{missing:0}) // Nothing twice.
  assert.equal(count('obsidian'),4)
  const taken = () => lava.works(bot).digs.filter(d => frame.some(p => p.equals(new Vec3(...d.at)))).length
  assert.ok(taken() > 0) // A dark frame is only obsidian.
  assert.deepEqual(await portal.light(bot,request,signal),{lit:true})
  assert.equal(taken(),0) // An open portal stays, whoever built it.
  assert.ok(inside.every(p => bot.blockAt(p).name === 'nether_portal'))
})
