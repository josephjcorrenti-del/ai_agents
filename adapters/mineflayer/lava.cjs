'use strict'
// Work beside lava: pour water over it, take the water back, and dig the obsidian. Which place and how much is decided by the planner.
// He never stands or walks beside lava, and digs nothing that lava, water or fire touches.
const {Vec3} = require('vec3')
const {classify} = require('./terrain.cjs')
const {is, current} = require('./knowledge.cjs')
const {clear, elevation} = require('./elevation.cjs')
const {center} = require('./navigate.cjs')
const {look} = require('./mine.cjs')
const sides = [[1,0],[-1,0],[0,1],[0,-1]]
const six = [[0,1,0],[0,-1,0],[1,0,0],[-1,0,0],[0,0,1],[0,0,-1]]
const ways = {west:[-1,0],east:[1,0],north:[0,-1],south:[0,1]}
const reach = 20, flow = 7, arm = 4.4
const read = (bot,p) => bot.blockAt(p,false)
const at = p => [p.x,p.y,p.z]
const source = b => b?.name === 'lava' && Number(b.getProperties().level) === 0
const spring = b => b?.name === 'water' && Number(b.getProperties().level) === 0
const free = b => !!b && classify(b,'feet') !== 'blocked'
const held = (bot,name) => bot.inventory.items().find(i => i.name === name)
const stands = (bot,p) => classify(read(bot,p.offset(0,-1,0)),'floor') === 'clear' && free(read(bot,p)) && free(read(bot,p.offset(0,1,0)))
const ready = bot => bot.game.dimension === 'overworld' && bot.game.gameMode === 'survival' && bot.entity.onGround && !bot.currentWindow

// Nothing that burns beside him, at his feet, at his head or in the floor.
function safe(bot, p) {
  for (let x=-1;x<=1;x++) for (let z=-1;z<=1;z++) for (let y=-1;y<=1;y++) {
    const b = read(bot,p.offset(x,y,z))
    if (!b || b.name === 'lava' || /fire$/.test(b.name)) return false
  }
  return true
}

// Where he can walk from here without getting beside lava, each place with the one before it.
function around(bot) {
  const here = bot.entity.position.floored(), found = new Map([[here.toString(),{p:here,from:null}]]), queue = [here]
  if (!stands(bot,here)) return found
  for (let i=0;i<queue.length && found.size<1200;i++) for (const [x,z] of sides) for (const y of [0,1,-1]) {
    const p = queue[i], q = p.offset(x,y,z)
    if (found.has(q.toString()) || Math.max(Math.abs(q.x-here.x),Math.abs(q.y-here.y),Math.abs(q.z-here.z)) > reach || !stands(bot,q) || !safe(bot,q)) continue
    if (y && !clear(bot,y > 0 ? p : q,y > 0 ? q : p,true)) continue
    found.set(q.toString(),{p:q,from:p})
    queue.push(q)
  }
  return found
}
function path(found, p) {
  const way = []
  for (let q=p; q; q=found.get(q.toString()).from) way.unshift(at(q))
  return way
}

// How many blocks of still lava water from here runs over. It spreads seven blocks over level ground.
function gains(bot, p) {
  const seen = new Set([p.toString()])
  let ring = [p], count = 0
  for (let far=0;far<flow;far++) {
    const next = []
    for (const q of ring) for (const [x,z] of sides) {
      const r = q.offset(x,0,z), floor = read(bot,r.offset(0,-1,0))
      if (seen.has(r.toString()) || !is('open',read(bot,r)) || !floor || floor.name !== 'lava' && floor.boundingBox !== 'block') continue
      seen.add(r.toString())
      if (source(floor)) count++
      next.push(r)
    }
    ring = next
  }
  return count
}

// He stands on one line with the water and the lava, with the water between. So it pushes him away from the lava. From one step higher it does not reach him.
function pourable(bot, stand, pour) {
  const dx = pour.x-stand.x, dz = pour.z-stand.z
  if (![0,1].includes(stand.y-pour.y) || Math.abs(dx)+Math.abs(dz) !== 1 || !stands(bot,stand) || !safe(bot,stand)) return false
  const over = pour.offset(dx,0,dz), behind = stand.offset(-dx,0,-dz)
  return is('open',read(bot,pour)) && free(read(bot,stand.offset(dx,0,dz))) && free(read(bot,stand.offset(dx,1,dz))) && classify(read(bot,pour.offset(0,-1,0)),'floor') === 'clear' && is('open',read(bot,over)) && source(read(bot,over.offset(0,-1,0))) &&
    (pour.y < stand.y || !free(read(bot,behind)) || stands(bot,behind) && safe(bot,behind))
}

const close = (bot,p) => six.some(d => { const b = read(bot,p.offset(...d)); return !b || ['water','lava','bubble_column'].includes(b.name) || is('hazard',b) })
// The frame of an open portal, whoever built it. It stays.
const framing = (bot,p) => [-1,0,1].some(x => [-1,0,1].some(y => [-1,0,1].some(z => read(bot,p.offset(x,y,z))?.name === 'nether_portal')))
// Obsidian that can go, from a place beside it. What falls into a hole at his feet he can step down to.
function diggable(bot, stand, p) {
  const b = read(bot,p), up = p.y-stand.y
  if (b?.name !== 'obsidian' || Math.abs(p.x-stand.x)+Math.abs(p.z-stand.z) !== 1 || up < -1 || up > 3 || close(bot,p) || framing(bot,p) || is('falls',read(bot,p.offset(0,1,0)))) return false
  if (classify(read(bot,p.offset(0,-1,0)),'floor') !== 'clear' && up < 1) return false // It would fall out of reach.
  return up !== -1 || free(read(bot,p.offset(0,1,0))) && free(read(bot,p.offset(0,2,0)))
}

// What can be done here: where to pour, and which obsidian to dig, each with the way there. The best first.
function works(bot) {
  const found = around(bot), places = [...found.values()].map(f => f.p), here = bot.entity.position.floored()
  const pours = [], digs = new Map()
  let lava = 0, still = 0, obsidian = 0
  for (let x=-reach;x<=reach;x++) for (let z=-reach;z<=reach;z++) for (let y=-8;y<=8;y++) {
    const b = read(bot,here.offset(x,y,z))
    if (b?.name === 'lava') { lava++; if (source(b) && is('open',read(bot,here.offset(x,y+1,z)))) still++ }
    if (b?.name === 'obsidian') obsidian++
  }
  for (const [far,stand] of places.entries()) for (const [x,z] of sides) {
    const pour = stand.offset(x,0,z)
    for (const p of [pour,pour.offset(0,-1,0)]) if (pourable(bot,stand,p)) pours.push({stand,pour:p,far})
    for (const y of [0,-1,1,2,3]) {
      const p = pour.offset(0,y,0)
      if (diggable(bot,stand,p) && !digs.has(p.toString())) digs.set(p.toString(),{stand,p,far,up:y})
    }
  }
  const best = pours.slice(0,40).map(o => ({...o,gain:gains(bot,o.pour)})).sort((a,b) => b.gain-a.gain || a.far-b.far).slice(0,4)
  // From inside the pool before from its edge, where he has to climb in and out every time.
  const order = [...digs.values()].sort((a,b) => (a.up < 0)-(b.up < 0) || a.far-b.far).slice(0,24)
  return {lava,still,obsidian,pours:best.map(o => ({stand:at(o.stand),pour:at(o.pour),gain:o.gain,path:path(found,o.stand)})),
    digs:order.map(o => ({at:at(o.p),stand:at(o.stand),path:path(found,o.stand)}))}
}

const point = p => Array.isArray(p) && p.length === 3 && p.every(Number.isSafeInteger)
// Pour the water, hold his place against the current until all the lava it reaches is hard, and take it back.
// Once poured, nothing but the end of the connection keeps him from taking it back.
async function quench(bot, {pour}, signal) {
  if (!point(pour)) throw Error('invalid-command')
  const p = new Vec3(...pour), stand = bot.entity.position.floored(), ground = p.offset(0,-1,0)
  if (!ready(bot) || !held(bot,'water_bucket')) throw Error('harvest-precondition')
  if (!pourable(bot,stand,p)) throw Error('unsafe-target')
  await center(bot,signal)
  const middle = stand.offset(.5,0,.5), [dx,dz] = [p.x-stand.x,p.z-stand.z]
  const left = () => { let n = 0; for (let x=-flow;x<=flow;x++) for (let z=-flow;z<=flow;z++) if (source(read(bot,ground.offset(x,0,z)))) n++; return n }
  const before = left()
  await bot.equip(held(bot,'water_bucket'),'hand')
  await bot.lookAt(ground.offset(.5,1,.5),true)
  await bot.waitForTicks(2)
  signal.throwIfAborted()
  bot.activateItem()
  for (let i=0;i<20 && !spring(read(bot,p));i++) await bot.waitForTicks(1)
  if (!spring(read(bot,p))) return {made:0,water:!!held(bot,'water_bucket')}
  const hold = async () => {
    // Behind his place he walks forward, and never further than to it.
    const back = (middle.x-bot.entity.position.x)*dx+(middle.z-bot.entity.position.z)*dz
    await bot.look(Math.atan2(-dx,-dz),bot.entity.pitch,true)
    bot.setControlState('forward',back > .1)
    await bot.waitForTicks(1)
  }
  try {
    for (let ticks=0,same=0,last=before;ticks<160 && same<30;ticks++) {
      await hold()
      const now = left()
      same = now === last && ticks > 20 ? same+1 : 0
      last = now
      if (signal.aborted) break
    }
    for (let tries=0;tries<12 && !held(bot,'water_bucket');tries++) {
      for (let i=0;i<10 && Math.hypot(middle.x-bot.entity.position.x,middle.z-bot.entity.position.z) > 1.5;i++) await hold()
      const bucket = held(bot,'bucket')
      if (!bucket || !spring(read(bot,p))) break
      if (bot.heldItem?.slot !== bucket.slot) await bot.equip(bucket,'hand')
      const aim = p.offset(.5,.6,.5)
      if (aim.distanceTo(bot.entity.position.offset(0,1.62,0)) > arm) { await hold(); continue }
      await bot.lookAt(aim,true)
      bot.activateItem()
      for (let i=0;i<8 && !held(bot,'water_bucket');i++) await bot.waitForTicks(1)
    }
  } finally { bot.clearControlStates() }
  // The water runs off, and he stands firm again.
  const wet = () => { for (let x=-flow-1;x<=flow+1;x++) for (let z=-flow-1;z<=flow+1;z++) for (const y of [0,1]) { const b = read(bot,ground.offset(x,y,z)); if (b?.name === 'water' && !spring(b)) return true } return false }
  for (let ticks=0;ticks<200;ticks++) {
    const here = bot.entity.position.floored()
    if (ticks%5 === 0 && !wet() && bot.entity.onGround && [[0,0],...sides].every(([x,z]) => read(bot,here.offset(x,0,z))?.name !== 'water') && read(bot,p)?.name !== 'water') break
    await bot.waitForTicks(1)
  }
  await center(bot,signal)
  return {made:before-left(),water:!!held(bot,'water_bucket')}
}

// Dig one block of obsidian and pick it up. Return whether he got it.
async function chip(bot, {target}, signal) {
  if (!point(target)) throw Error('invalid-command')
  const p = new Vec3(...target), here = bot.entity.position.floored(), count = () => bot.inventory.items().filter(i => i.name === 'obsidian').reduce((n,i) => n+i.count,0)
  if (!ready(bot) || !bot.inventory.emptySlotCount()) throw Error('harvest-precondition')
  if (!safe(bot,here) || !diggable(bot,here,p)) throw Error('unsafe-target')
  const b = read(bot,p), reserve = current().policy.mine.care
  const left = i => (i.maxDurability ?? 0)-(i.durabilityUsed ?? 0)
  const tool = bot.inventory.items().filter(i => i.name.endsWith('_pickaxe') && !i.enchants?.length && b.canHarvest(i.type) && left(i) > (i.maxDurability > reserve.mend_above ? reserve.mend_at : 1)).sort((a,b) => left(a)-left(b))[0]
  if (!tool) return {got:0,why:'hard'}
  await center(bot,signal)
  if (bot.heldItem?.slot !== tool.slot) await bot.equip(tool,'hand')
  const before = count(), refused = []
  let aim = look(bot,p)
  if (!aim.point || !bot.canDigBlock(b)) return {got:0,why:'hidden'}
  await bot.lookAt(aim.point,true)
  while (!bot.blockAtCursor(4)?.position.equals(p) && refused.push(aim.point) < 6 && (aim = look(bot,p,refused)).point) await bot.lookAt(aim.point,true)
  if (!bot.blockAtCursor(4)?.position.equals(p)) return {got:0,why:'hidden'}
  signal.throwIfAborted()
  // This takes more than nine seconds. Eating, or getting well, is no reason to stop.
  const stop = () => bot.stopDigging(), health = bot.health, struck = () => { if (bot.health < health) stop() }
  signal.addEventListener('abort',stop,{once:true})
  bot.on('health',struck)
  try { await bot.dig(b,true) } catch { return {got:0,why:'stopped'} } finally { signal.removeEventListener('abort',stop); bot.off('health',struck) }
  const wait = async ticks => { for (let i=0;i<ticks && count() === before;i++) await bot.waitForTicks(1) }
  await wait(24)
  const way = Object.keys(ways).find(k => here.x+ways[k][0] === p.x && here.z+ways[k][1] === p.z), back = {west:'east',east:'west',north:'south',south:'north'}[way]
  if (count() === before && p.y < here.y && stands(bot,p) && safe(bot,p) && clear(bot,p,here,true)) {
    await elevation(bot,'down',way,signal,false,1,2)
    await wait(20)
    await center(bot,signal)
    await elevation(bot,'up',back,signal,false)
  }
  await bot._syncWindow?.(bot.inventory)
  return {got:count()-before,...(count() === before ? {why:'lost'} : {})}
}
module.exports = {works, quench, chip, gains, safe}
