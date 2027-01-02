'use strict'
// Get about in the Nether: through the portal, and on ways he digs for himself through the rock. Out in the open there are lava, falls
// and ghasts, so he walks there only where none of that is near. Every block is checked again before it goes.
const {Vec3} = require('vec3')
const {classify} = require('./terrain.cjs')
const {is} = require('./knowledge.cjs')
const {elevation} = require('./elevation.cjs')
const {center} = require('./navigate.cjs')
const {tread, cut, around} = require('./mine.cjs')
const ways = {west:[-1,0],east:[1,0],north:[0,-1],south:[0,1]}
const axes = Object.values(ways)
const six = [[0,1,0],[0,-1,0],[1,0,0],[-1,0,0],[0,0,1],[0,0,-1]]
const sight = 48
const most = 24000 // Places he thinks about at once, and fewer when he is only looking for somewhere to go.
const few = 6000
const wide = 128   // So large is the part of the land he looks at, and he is in its middle.
const far = 160    // What a way may cost at most.
const apart = 12   // Looking from a place this close to an old one shows nothing new.
const at = p => [p.x,p.y,p.z]
const point = p => Array.isArray(p) && p.length === 3 && p.every(Number.isSafeInteger)
const read = (bot,p) => bot.blockAt(p,false)
const gate = b => b?.name === 'nether_portal'
const abroad = bot => bot.game?.dimension === 'the_nether'

// What matters about the blocks around, each looked at only once.
function view(bot) {
  const kinds = new Map(), cells = new Array(wide**3), none = {unknown:true}, o = bot.entity.position.floored().offset(-wide/2,-wide/2,-wide/2)
  const kind = b => {
    if (!b) return {unknown:true}
    if (!kinds.has(b.stateId)) {
      // Magma burns only whoever stands on it.
      const hot = b.name !== 'magma_block' && is('hazard',b) || /^(lava|fire|soul_fire|campfire|soul_campfire|wither_rose)$/.test(b.name), free = gate(b) || classify(b,'feet') !== 'blocked'
      kinds.set(b.stateId,{hot,free,gate:gate(b),magma:b.name === 'magma_block',falls:is('gravity',b) || is('falls',b),floor:classify(b,'floor') === 'clear',
        rock:!free && !hot && (is('rock',b) || b.name === 'nether_quartz_ore')})
    }
    return kinds.get(b.stateId)
  }
  return (x,y,z) => {
    const a = x-o.x, b = y-o.y, c = z-o.z
    if (a < 0 || b < 0 || c < 0 || a >= wide || b >= wide || c >= wide) return none
    const key = (a*wide+b)*wide+c, known = cells[key]
    if (known) return known
    const found = kind(read(bot,new Vec3(x,y,z)))
    cells[key] = found
    return found
  }
}

// Whether he may stand here, also when he has to dig the place out first. Nothing hot may touch it and nothing may fall on him.
// Returns false, or how: whether he could fall off, where he only sneaks, and whether the floor has to be laid first.
function fit(see, {x,y,z}) {
  // Magma is taken out, if nothing hot is under it, and something cooler laid in its place.
  const floor = see(x,y-1,z), pry = floor.magma && !see(x,y-2,z).hot, lay = pry || !floor.floor && floor.free
  if (!floor.floor && !lay || floor.hot || floor.falls || floor.gate) return false
  for (const h of [0,1]) { const b = see(x,y+h,z); if (!b.free && !b.rock || b.gate) return false }
  if (see(x,y+2,z).falls) return false
  for (let dy=-1;dy<=2;dy++) for (let dx=-1;dx<=1;dx++) for (let dz=-1;dz<=1;dz++) { const b = see(x+dx,y+dy,z+dz); if (b.hot || b.unknown) return false }
  return {lay,pry,edge:lay || axes.some(([dx,dz]) => see(x+dx,y,z+dz).free && [1,2,3].every(h => see(x+dx,y-h,z+dz).free))}
}
// The blocks that have to go for a step from p to q, or null when the step cannot be made.
function parts(see, p, q) {
  const cells = q.y > p.y ? [p.offset(0,2,0),q.offset(0,1,0),q] : q.y < p.y ? [q.offset(0,2,0),q.offset(0,1,0),q] : [q.offset(0,1,0),q], found = []
  for (const c of cells) {
    const b = see(c.x,c.y,c.z), over = see(c.x,c.y+1,c.z)
    if (!b.free && (!b.rock || over.falls) || over.hot) return null
    if (!b.free) found.push(c)
  }
  // Something loose over his head stops a jump, or comes down.
  if (q.y > p.y && [p,q].some(c => see(c.x,p.y+3,c.z).falls || see(c.x,p.y+3,c.z).hot)) return null
  return found
}

// The cheapest way to a place for which `done` holds. What is dug costs more than what is open, and under an open sky he is seen from afar.
function search(bot, see, done, value, goals=[]) {
  const start = bot.entity.position.offset(0,.07,0).floored(), key = p => p.x+','+p.y+','+p.z
  const best = new Map([[key(start),0]]), from = new Map(), shut = new Set()
  // With something in sight he looks in that direction first.
  const ahead = p => { let least = goals.length ? Infinity : 0; for (const g of goals) least = Math.min(least,Math.abs(g.x-p.x)+Math.abs(g.y-p.y)+Math.abs(g.z-p.z)); return 3*least }
  const offset = ahead(start), slot = (p,cost) => Math.max(0,cost+ahead(p)), buckets = []
  buckets[offset] = [start]
  let chosen = null, top = -Infinity, seen = 0
  const trace = p => { const path = []; for (let q=p;q;q=from.get(key(q))) path.unshift(at(q)); return path }
  for (let n=0;n<buckets.length && n<=far*2+offset;n++) for (const p of buckets[n] ?? []) {
    const name = key(p), cost = best.get(name)
    if (shut.has(name)) continue
    shut.add(name)
    if (++seen > (goals.length ? most : few)) return {path:null,near:chosen && trace(chosen)}
    if (done(p)) return {path:trace(p),cost:cost/2}
    const worth = value?.(p,cost/2)
    if (worth > top) { top = worth; chosen = p }
    for (const [dx,dz] of axes) for (const dy of [0,1,-1]) {
      const q = p.offset(dx,dy,dz), other = key(q)
      if (shut.has(other)) continue
      const how = fit(see,q)
      // A floor is laid on the level only, where the last one ends.
      if (!how || how.lay && dy) continue
      // Out of a portal he steps on the level.
      if (dy && see(p.x,p.y,p.z).gate) continue
      const dug = parts(see,p,q)
      if (!dug) continue
      const open = [2,3,4,5].every(h => see(q.x,q.y+h,q.z).free), next = cost+2+dug.length*2+(dy ? 1 : 0)+(open ? 4 : 0)+(how.edge ? 10 : 0)+(how.lay ? 16 : 0)
      if (next < (best.get(other) ?? Infinity)) { best.set(other,next); from.set(other,p); (buckets[Math.max(n,slot(q,next))] ??= []).push(q) }
    }
  }
  return {path:null,near:chosen && trace(chosen)}
}

const sound = (see,o) => six.every(([x,y,z]) => { const b = see(o.x+x,o.y+y,o.z+z); return !b.hot && !b.unknown })
// From where an ore can be dug: beside it with the feet or the head, or right below.
const reaches = p => [...axes.flatMap(([x,z]) => [p.offset(x,0,z),p.offset(x,1,z)]),p.offset(0,2,0)]

// What he sees of an ore from here.
function shown(bot, name) {
  const eye = bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0), id = bot.registry.blocksByName[name]?.id
  if (id === undefined) return []
  return bot.findBlocks({matching:id,maxDistance:sight,count:1500}).filter(p => six.some(([x,y,z]) => classify(read(bot,p.offset(x,y,z)),'feet') !== 'blocked') && [[.5,.5,.5],[.5,.95,.5],[.5,.05,.5],[.05,.5,.5],[.95,.5,.5],[.5,.5,.05],[.5,.5,.95]].some(d => {
    const way = p.offset(...d).minus(eye)
    return bot.world.raycast(eye,way.normalize(),sight+2)?.position?.equals(p)
  })).slice(0,64)
}

// Look around. `ore` is what he is after, `known` where he saw it before, and `been` from where he has looked. With `back` he looks for the way to the gate.
function scout(bot, {ore,known=[],been=[],back=null}) {
  if (typeof ore !== 'string' || ![known,been].every(l => Array.isArray(l) && l.every(point)) || back !== null && !point(back)) throw Error('invalid-command')
  const see = view(bot), here = bot.entity.position.offset(0,.07,0).floored()
  if (back) {
    const goal = new Vec3(...back), beside = p => p.y === goal.y && Math.abs(p.x-goal.x)+Math.abs(p.z-goal.z) === 1
    const found = search(bot,see,beside,p => -p.distanceTo(goal),[goal])
    return {way:found.path,near:found.path ? null : found.near}
  }
  const name = p => read(bot,p)?.name, places = new Map()
  for (const p of [...shown(bot,ore),...known.map(p => new Vec3(...p))]) if (name(p) === ore) places.set(p.toString(),p)
  const good = new Set([...places.values()].filter(p => sound(see,p)).map(String)), old = been.map(p => new Vec3(...p))
  const reach = p => reaches(p).find(q => good.has(q.toString()))
  const goals = [...good].length ? [...places.values()].filter(p => good.has(p.toString())) : []
  const found = search(bot,see,p => !gate(read(bot,p)) && !!reach(p),(p,cost) => old.some(o => o.distanceTo(p) < apart) || p.distanceTo(here) < 4 ? -Infinity :
    goals.length ? -Math.min(...goals.slice(0,12).map(g => g.distanceTo(p)))*3-cost : -Math.abs(cost-40)+([2,3,4,5].every(h => see(p.x,p.y+h,p.z).free) ? 30 : 0),goals.sort((a,b) => a.distanceTo(here)-b.distanceTo(here)).slice(0,12))
  return {ores:[...places.values()].map(at),way:found.path,take:found.path ? at(reach(new Vec3(...found.path.at(-1)))) : null,near:found.path ? null : found.near}
}

// One step on the level without much ado, into a portal or out of it.
async function pace(bot, cell, signal) {
  const goal = cell.offset(.5,0,.5)
  try {
    for (let tick=0;tick<80;tick++) {
      signal.throwIfAborted()
      const p = bot.entity.position, dx = goal.x-p.x, dz = goal.z-p.z
      if (Math.hypot(dx,dz) < .12) break
      await bot.look(Math.atan2(-dx,-dz),0,true)
      bot.setControlState('sneak',true)
      bot.setControlState('forward',true)
      await bot.waitForTicks(1)
      if (Math.abs(bot.entity.position.y-cell.y) > .6) throw Error('route-changed')
    }
  } finally { bot.clearControlStates() }
  await bot.waitForTicks(4)
  return bot.entity.position.offset(0,.07,0).floored().equals(cell)
}

const ready = bot => bot.game.gameMode === 'survival' && bot.entity.onGround && !bot.currentWindow

// Lay the floor of the next place, against the one he stands on.
async function floor(bot, p, q) {
  const item = bot.inventory.items().filter(i => is('rubble',i) && !is('falls',i)).sort((a,b) => b.count-a.count)[0]
  if (!item) return false
  if (bot.heldItem?.slot !== item.slot) await bot.equip(item,'hand')
  const d = q.minus(p), wall = p.offset(0,-1,0)
  await bot.lookAt(wall.offset(.5,.5,.5).plus(d.scaled(.5)),true)
  try { await bot.placeBlock(read(bot,wall),d) } catch { /* Judged by the block itself. */ }
  await bot._syncWindow?.(bot.inventory)
  await bot.waitForTicks(3)
  return classify(read(bot,q.offset(0,-1,0)),'floor') === 'clear'
}

// Dig the next place out and see to its floor. Judged anew before each block, for what is behind it may run in. Return what is in the way, or null.
async function prepare(bot, p, q, own, signal, stop=() => false) {
  for (let tries=0;tries<12;tries++) {
    const how = fit(view(bot),q), left = how ? parts(view(bot),p,q) : null
    if (!left) return 'changed'
    if (!left.length && !how.lay) return null
    if (left.length || how.pry) {
      const result = await cut(bot,left[0] ?? q.offset(0,-1,0),own,signal,'begun',false,'judged')
      if (result !== 'dug') return result
    } else if (!await floor(bot,p,q)) return 'floorless'
    if (stop()) return 'stopped'
    await bot.waitForTicks(1)
  }
  return 'changed'
}

// Go along a way and dig what is in it. Ends settled on one of its places.
async function bore(bot, {path}, signal, halted=() => false) {
  if (!Array.isArray(path) || path.length < 2 || path.length > 400 || !path.every(point) ||
      !path.every((p,i) => !i || Math.abs(p[0]-path[i-1][0])+Math.abs(p[2]-path[i-1][2]) === 1 && Math.abs(p[1]-path[i-1][1]) <= 1)) throw Error('invalid-command')
  const way = path.map(p => new Vec3(...p)), health = bot.health, began = Date.now()
  if (!abroad(bot) || !ready(bot) || !bot.entity.position.offset(0,.07,0).floored().equals(way[0])) throw Error('start-mismatch')
  const own = around(bot)
  const stop = () => halted() || bot.health < health
  let i = 0, why = null
  while (i < way.length-1) {
    signal.throwIfAborted()
    if (stop()) { why = 'stopped'; break }
    if (Date.now()-began > 45000) { why = 'time'; break }
    const see = view(bot), p = way[i], q = way[i+1]
    if (gate(read(bot,p))) {
      if (why = await prepare(bot,p,q,own,signal,stop)) break
      if (!await pace(bot,q,signal)) { why = 'stalled'; break }
      i++
      continue
    }
    // As far as it is open he walks.
    let end = i
    while (end < way.length-1 && end-i < 16 && fit(see,way[end+1]).edge === false && (end > i || fit(see,p).edge === false) && parts(see,way[end],way[end+1])?.length === 0) end++
    if (end > i) {
      try {
        const done = await tread(bot,{path:path.slice(i,end+1)},signal,halted)
        i += done.steps
        if (done.halted) { why = 'stopped'; break }
      } catch (error) { if (signal.aborted) throw error; why = error.message; break }
      continue
    }
    const ledge = fit(see,q).edge || fit(see,p).edge
    if (why = await prepare(bot,p,q,own,signal,stop)) break
    if (!ledge) continue
    // Where he could fall off he sneaks, one step at a time.
    try {
      if (p.y === q.y) { if (!await pace(bot,q,signal)) { why = 'stalled'; break } }
      else {
        await center(bot,signal)
        await elevation(bot,q.y > p.y ? 'up' : 'down',Object.keys(ways).find(k => ways[k][0] === q.x-p.x && ways[k][1] === q.z-p.z),signal,false,1,2)
      }
      i++
    } catch (error) { if (signal.aborted) throw error; why = error.message; break }
  }
  // Where he is now counts, also when something has pushed him.
  const stand = bot.entity.position.offset(0,.07,0).floored(), now = way.findIndex(p => p.equals(stand))
  return {steps:now >= 0 ? now : i,...(why ? {why} : {}),...(now < 0 ? {off:true} : {})}
}

// Take one ore within reach, and fetch what fell.
async function pluck(bot, {target}, signal) {
  if (!point(target)) throw Error('invalid-command')
  const p = new Vec3(...target), here = bot.entity.position.offset(0,.07,0).floored(), name = read(bot,p)?.name
  if (!abroad(bot) || !ready(bot) || !/_ore$/.test(name ?? '') || !bot.inventory.emptySlotCount()) throw Error('harvest-precondition')
  const see = view(bot)
  if (!reaches(here).some(q => q.equals(p)) || !sound(see,p)) throw Error('unsafe-target')
  const total = () => bot.inventory.items().reduce((n,i) => n+i.count,0), before = total()
  await center(bot,signal)
  const own = around(bot)
  let result = await cut(bot,p,own,signal,'begun',false,'judged')
  // Something may hide it: then that goes first.
  if (result === 'hidden' && p.y > here.y) { const q = p.offset(0,-1,0), b = see(q.x,q.y,q.z); if (b.rock && await cut(bot,q,own,signal,'begun',false,'judged') === 'dug') result = await cut(bot,p,own,signal,'begun',false,'judged') }
  if (result !== 'dug') return {got:0,why:result}
  for (let i=0;i<16 && total() === before;i++) await bot.waitForTicks(1)
  // It lies where the ore was. He goes there and back when that is safe.
  if (total() === before && p.y === here.y && fit(view(bot),p) && parts(view(bot),here,p)?.length === 0) {
    await tread(bot,{path:[at(here),at(p)]},signal)
    for (let i=0;i<12 && total() === before;i++) await bot.waitForTicks(1)
  }
  await bot._syncWindow?.(bot.inventory)
  return {got:total()-before}
}

// The lowest block of the portal nearest to here, at the height of the feet.
function arch(bot) {
  const here = bot.entity.position, id = bot.registry.blocksByName.nether_portal.id
  const found = bot.findBlocks({matching:id,maxDistance:24,count:60}).filter(p => !gate(read(bot,p.offset(0,-1,0)))).sort((a,b) => a.distanceTo(here)-b.distanceTo(here))[0]
  return found ? at(found) : null
}

// Step into a portal from beside it and stand still until he is in the other world. When something has put it out, he lights it again first.
async function pass(bot, {gate:place}, signal) {
  if (!point(place)) throw Error('invalid-command')
  let cell = new Vec3(...place), here = bot.entity.position.offset(0,.07,0).floored(), inside = gate(read(bot,here))
  const world = bot.game.dimension
  if (inside && ready(bot)) {
    // A portal does not take whoever has just come out of it. He steps out and in again.
    const see = view(bot), out = axes.map(([x,z]) => here.offset(x,0,z)).sort((a,b) => (fit(see,a)?.lay ? 1 : 0)-(fit(see,b)?.lay ? 1 : 0)).find(q => fit(see,q))
    if (out && !await prepare(bot,here,out,around(bot),signal) && await pace(bot,out,signal)) { await bot.waitForTicks(15); cell = here; here = out; inside = false }
  }
  if (!ready(bot) || !inside && (here.y !== cell.y || Math.abs(here.x-cell.x)+Math.abs(here.z-cell.z) !== 1)) throw Error('start-mismatch')
  if (!inside && !gate(read(bot,cell))) {
    const flint = bot.inventory.items().find(i => i.name === 'flint_and_steel'), sill = read(bot,cell.offset(0,-1,0))
    if (!flint || sill?.name !== 'obsidian' || !is('open',read(bot,cell))) return {through:false,why:'dark'}
    await bot.equip(flint,'hand')
    await bot.lookAt(cell.offset(.5,0,.5),true)
    signal.throwIfAborted()
    await bot.activateBlock(sill,new Vec3(0,1,0))
    for (let i=0;i<20 && !gate(read(bot,cell));i++) await bot.waitForTicks(1)
    if (!gate(read(bot,cell))) return {through:false,why:'dark'}
  }
  if (!inside && !await pace(bot,cell,signal) && bot.game.dimension === world) return {through:false,why:'stalled'}
  for (let i=0;i<900 && bot.game.dimension === world;i++) await bot.waitForTicks(1)
  if (bot.game.dimension === world) return {through:false,why:'closed'}
  // A new part of that world takes the server a while. The land over there comes in bit by bit.
  await bot.waitForTicks(20)
  await bot.waitForChunksToLoad()
  for (let i=0;i<200 && !(bot.entity.onGround && read(bot,bot.entity.position));i++) await bot.waitForTicks(1)
  const found = arch(bot)
  if (!abroad(bot)) {
    // At home he goes on from beside the portal, where the ways he knows begin.
    const now = bot.entity.position.offset(0,.07,0).floored(), see = view(bot), out = axes.map(([x,z]) => now.offset(x,0,z)).find(q => fit(see,q)?.lay === false && parts(see,now,q)?.length === 0)
    if (gate(read(bot,now)) && out) await pace(bot,out,signal)
  }
  return {through:true,world:bot.game.dimension,gate:found}
}
module.exports = {abroad, scout, bore, pluck, pass, arch, view, fit}
