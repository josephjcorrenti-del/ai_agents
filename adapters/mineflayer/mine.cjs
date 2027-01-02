'use strict'
// Work underground: look around, walk stairs, dig a way or ore, put up torches and drop rubble. Where to go and
// what to dig is decided by the planner. Every block is checked here, before it is touched.
const {Vec3} = require('vec3')
const {classify, known} = require('./terrain.cjs')
const {is, current} = require('./knowledge.cjs')
const {elevation, clear} = require('./elevation.cjs')
const {navigate, center, settle} = require('./navigate.cjs')
const {sideAim} = require('./mining.cjs')
const {glide} = require('./glide.cjs')
const reach = 20 // How far he looks along open ways.
const most = 600 // Places reported at once.
const sight = 16
// The middle of a block and of its sides. Just below the surface, so that he also sees ore in a wall he looks along.
const faces = [[.5,.5,.5],[.5,.99,.5],[.5,.01,.5],[.01,.5,.5],[.99,.5,.5],[.5,.5,.01],[.5,.5,.99]]
const glow = 14 // How far torches are noticed.
const judge = 31 // So close he can tell whether a spawner is lit, or gone.
const nest = 32 // How far spawners are noticed. One wakes when he is within 16 blocks, so he has to know before that.
const ways = {west:[-1,0],east:[1,0],north:[0,-1],south:[0,1]}
const axes = Object.values(ways)
const six = [[0,1,0],[0,-1,0],[1,0,0],[-1,0,0],[0,0,1],[0,0,-1]]
const read = (bot,p) => bot.blockAt(p,false)
const at = p => [p.x,p.y,p.z]
const point = p => Array.isArray(p) && p.length === 3 && p.every(Number.isSafeInteger)
const ore = b => !!b && /_ore$/.test(b.name)
const falls = b => is('gravity',b) || is('falls',b)
const free = b => !!b && classify(b,'feet') !== 'blocked'
const wet = b => ['water','bubble_column'].includes(b.name) || String(b.getProperties?.()?.waterlogged) === 'true' || is('impassable',b) || is('hazard',b)
const stands = (bot,p) => classify(read(bot,p.offset(0,-1,0)),'floor') === 'clear' && free(read(bot,p)) && free(read(bot,p.offset(0,1,0)))
const pickaxes = bot => bot.inventory.items().filter(i => i.name.endsWith('_pickaxe') && !i.enchants?.length)
const left = i => (i.maxDurability ?? 0)-(i.durabilityUsed ?? 0)
const swift = i => current().policy.mine.swift.includes(i.name) // Used for everything, because it digs fast and lasts long.
const fine = i => i.maxDurability > care().spare_above && !swift(i) // Iron and better. Kept for ore that nothing cheaper in his bag can break.
const care = () => current().policy.mine.care // From how many uses on a tool is spared, and when it is put aside to be mended.
const kept = i => i.maxDurability > care().mend_above ? care().mend_at : 0 // Everything cheaper is used until it breaks.
const usable = i => left(i) > kept(i)
const cheap = (a,b) => swift(b)-swift(a) || a.maxDurability-b.maxDurability || left(a)-left(b)
const choose = picks => picks.filter(usable).sort(cheap)[0]

// A place for a station in a room he dug: next to him on the same level, on solid rock, below ground.
function niche(bot, p) {
  const here = bot.entity.position.floored(), q = p.offset(0,-1,0), pos = bot.entity.position
  return p.y === here.y && Math.abs(p.x-here.x)+Math.abs(p.z-here.z) === 1 && !sky(bot,here) &&
    read(bot,p)?.name === 'air' && free(read(bot,p.offset(0,1,0))) && (is('rock',read(bot,q)) || falls(read(bot,q)) && firm(bot,q)) &&
    !(Math.abs(pos.x-p.x-.5) < .85 && Math.abs(pos.z-p.z-.5) < .85) &&
    !Object.values(bot.entities ?? {}).some(e => e !== bot.entity && e.position && e.position.distanceTo(p.offset(.5,.5,.5)) < 1.4)
}
const below = bot => !sky(bot,bot.entity.position.floored())

// Under the open sky, or with only a tree above.
function sky(bot, p) {
  for (let y=2;y<=32;y++) {
    const b = read(bot,p.offset(0,y,0))
    if (b && !free(b) && !is('leaves',b) && !is('log',b)) return false
  }
  return true
}

// Everywhere he can walk from here with steps of one block that can also be climbed back.
function open(bot, here=bot.entity.position.floored(), limit=most) {
  const found = new Map(), queue = [here]
  if (!stands(bot,here)) return []
  found.set(here.toString(),here)
  for (let i=0;i<queue.length && found.size<limit;i++) {
    for (const [x,z] of axes) for (const y of [0,1,-1]) {
      const p = queue[i], q = p.offset(x,y,z)
      if (found.has(q.toString()) || Math.max(Math.abs(q.x-here.x),Math.abs(q.y-here.y),Math.abs(q.z-here.z)) > reach || !stands(bot,q)) continue
      if (y && !clear(bot,y > 0 ? p : q,y > 0 ? q : p,true)) continue
      found.set(q.toString(),q)
      queue.push(q)
    }
  }
  return queue
}

// Steps between these places that look like one block up, but cannot be climbed, for example under a low ceiling: [lower, upper].
function barriers(bot, places) {
  const known = new Set(places.map(String)), found = []
  for (const p of places) for (const [x,z] of axes) {
    const q = p.offset(x,1,z)
    if (known.has(q.toString()) && !clear(bot,p,q,true)) found.push([at(p),at(q)])
  }
  return found
}

// A corner that nobody can walk to, such as the hole that ore leaves behind. Its floor is not needed.
const niches = 6
function corner(bot, p) {
  const found = open(bot,p,niches+1), here = bot.entity.position.floored()
  return found.length > 0 && found.length <= niches && !found.some(q => q.equals(here))
}

// The light level here from torches, lanterns, glowstone and lava, 0 to 15. Daylight does not count: it is gone at night.
// The server tells it only when the chunk is loaded. After that every game works it out for itself, and so does he:
// one less with every block, and through nothing solid.
function light(bot, here) {
  const seen = new Set([here.toString()]), facts = b => bot.registry?.blocksByName?.[b?.name]
  const gives = b => b && (/torch$|lantern$|glowstone$/.test(b.name) || b.name === 'lava') ? facts(b)?.emitLight ?? 0 : 0
  let best = 0
  for (let ring=[here],far=0; ring.length && far+best<15; far++) {
    const next = []
    for (const p of ring) {
      const b = read(bot,p)
      best = Math.max(best,gives(b)-far)
      if (far && (!b || facts(b)?.filterLight === 15)) continue
      for (const d of six) { const q = p.offset(...d); if (!seen.has(q.toString())) { seen.add(q.toString()); next.push(q) } }
    }
    ring = next
  }
  return best
}

// Whether every spot where this spawner can put a monster is well lit: four blocks to each side, one up and one down.
// Nothing comes out of it then. Judged again after a while, because a torch can go.
const judged = new WeakMap()
function tame(bot, p) {
  if (!judged.has(bot)) {
    const memory = {tick:0,spots:new Map()}
    judged.set(bot,memory)
    bot.on?.('physicsTick',() => { memory.tick++ })
  }
  const known = judged.get(bot), key = p.toString(), last = known.spots.get(key)
  if (last && known.tick-last.at < 400) return last.lit
  let lit = true
  for (let x=-4;lit && x<=4;x++) for (let y=-1;lit && y<=1;y++) for (let z=-4;lit && z<=4;z++) {
    const q = p.offset(x,y,z), b = read(bot,q)
    lit = !!b && (!free(b) && !/torch$|^cobweb$/.test(b.name) || light(bot,q) >= current().policy.mine.caves.lit)
  }
  known.spots.set(key,{at:known.tick,lit})
  return lit
}

function prospect(bot) {
  const here = bot.entity.position.floored(), eye = bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0)
  const ores = [], near = [], lights = [], picks = pickaxes(bot).filter(usable)
  for (let x=-sight;x<=sight;x++) for (let y=-sight;y<=sight;y++) for (let z=-sight;z<=sight;z++) {
    const p = here.offset(x,y,z), b = read(bot,p)
    if (!b) continue
    const close = Math.max(Math.abs(x),Math.abs(y),Math.abs(z)) <= glow
    if (ore(b) && p.distanceTo(here) <= 3) near.push(at(p)) // Only to tell whether ore he remembers is still there.
    if (close && /torch$|lantern$|glowstone$/.test(b.name)) lights.push(at(p))
    else if (ore(b) && faces.some(d => {
      const way = p.offset(...d).minus(eye)
      return bot.world?.raycast(eye,way.normalize(),sight+4)?.position?.equals(p)
    })) ores.push({name:b.name,at:at(p),hard:!picks.some(i => b.canHarvest(i.type))})
  }
  const spawners = (bot.findBlocks?.({matching:b => /spawner$/.test(b.name),maxDistance:nest,count:16}) ?? []).map(at)
  const lit = spawners.filter(p => new Vec3(...p).distanceTo(here) <= judge && tame(bot,new Vec3(...p)))
  const places = open(bot)
  // Places he could walk to, but does not see from here.
  const unseen = places.filter(p => { const way = p.offset(.5,1,.5).minus(eye), far = way.norm(); return far > 1.5 && (far > sight || bot.world?.raycast(eye,way.normalize(),far)) }).map(at)
  // What his pickaxes can break, also for ore that he remembers and does not see from here.
  const breaks = Object.values(bot.registry?.blocksByName ?? {}).filter(b => ore(b) && picks.some(i => !b.harvestTools || b.harvestTools[i.type])).map(b => b.name)
  return {light:light(bot,here),places:places.map(at),barred:barriers(bot,places),whole:places.length < most,unseen,sky:places.filter(p => sky(bot,p)).map(at),ores:ores.slice(0,64),near,breaks,lights,spawners,lit,judge,room:bot.inventory.emptySlotCount(),
    tools:pickaxes(bot).flatMap(i => Array(i.count).fill({name:i.name,remaining:swift(i) ? Math.max(0,left(i)-kept(i)) : left(i),...(fine(i) ? {fine:true} : {})}))}
}

const ready = bot => known(bot) && bot.game.gameMode === 'survival' && bot.entity.onGround && !bot.currentWindow

// Run along a straight way, level or up, without stopping on every step, with something behind him. Ends settled on one of its places.
async function flee(bot, steps, signal, ahead) {
  const [x0,,z0] = steps[0], [x1,,z1] = steps[1], dx = x1-x0, dz = z1-z0, last = steps.at(-1)
  await bot.look(Math.atan2(-dx,-dz),0,true)
  const off = () => { const p = bot.entity.position; return dx ? p.z-z0-.5 : p.x-x0-.5 }
  // Rounding lets him slip into a step now and then. The server puts him back, and pushing on would only repeat it.
  let back = false
  const corrected = () => { back = true }
  bot.on('forcedMove',corrected)
  try {
    for (let tick=0;tick<14*steps.length;tick++) {
      signal.throwIfAborted()
      if (back) {
        bot.clearControlStates()
        await bot.waitForTicks(2)
        bot.setControlState('jump',true)
        await bot.waitForTicks(3)
        back = false
      }
      const p = bot.entity.position
      if ((last[0]+.5-p.x)*dx+(last[2]+.5-p.z)*dz <= .35 || Math.abs(off()) > .2) break
      const n = Math.max(0,Math.floor((p.x-x0-.5)*dx+(p.z-z0-.5)*dz+.5)), rise = k => (steps[n+k]?.[1] ?? Infinity) > steps[n]?.[1]
      if (tick%5 === 4 && ahead(steps[n+1])) break
      // A wall on both sides keeps him on the steps. He looks a little inwards when he drifts.
      await bot.look(Math.atan2(-(dx-(dz ? off() : 0)),-(dz-(dx ? off() : 0))),0,true)
      bot.setControlState('forward',true)
      bot.setControlState('jump',rise(1))
      bot.setControlState('sprint',!rise(1) && !rise(2) && n+3 < steps.length)
      await bot.waitForTicks(1)
    }
  } finally {
    bot.off('forcedMove',corrected)
    bot.clearControlStates()
  }
  for (let still=0,ticks=0,was=bot.entity.position.clone();still<2 && ticks<30;ticks++) {
    await bot.waitForTicks(1)
    still = bot.entity.onGround && bot.entity.position.distanceTo(was) < .01 ? still+1 : 0
    was = bot.entity.position.clone()
  }
  const here = bot.entity.position.floored(), at = steps.findIndex(([x,y,z]) => here.x === x && here.y === y && here.z === z)
  if (at < 0) throw Error('outside-tolerance')
  return at
}

// How many steps lead straight on from here, level or up, with nothing to fall into beside them and with room to jump.
function flight(bot, path) {
  const [dx,dz] = path.length > 1 ? [path[1][0]-path[0][0],path[1][2]-path[0][2]] : []
  let n = 0
  while (n+1 < path.length) {
    const p = new Vec3(...path[n]), q = new Vec3(...path[n+1])
    if (q.x-p.x !== dx || q.z-p.z !== dz || q.y < p.y || !clear(bot,p,q,q.y > p.y)) break
    // Beside him is a wall, or at least a floor, so that he cannot fall off when he drifts.
    if ([p,q].some(s => [1,-1].some(side => [0,-1].every(h => free(read(bot,s.offset(dz*side,h,dx*side))))))) break
    n++
  }
  return n
}

// Follow a way of level parts and single steps. Always ends settled on one of its places.
// In `danger` nothing stops him except a monster `ahead`.
async function tread(bot, {path,danger=false}, signal, halted=() => false, ahead=() => false) {
  if (!Array.isArray(path) || path.length < 2 || path.length > 17 || !path.every(point) ||
      !path.every((p,i) => !i || Math.abs(p[0]-path[i-1][0])+Math.abs(p[2]-path[i-1][2]) === 1 && Math.abs(p[1]-path[i-1][1]) <= 1)) throw Error('invalid-command')
  const first = new Vec3(...path[0])
  // A blow lifts him off the ground for a moment.
  for (let ticks=0;danger === true && !bot.entity.onGround && ticks<20;ticks++) await bot.waitForTicks(1)
  // After a bite he may stand on the edge of a step. In danger he gets back on it first.
  if (danger === true && ready(bot) && !bot.entity.position.floored().equals(first) && bot.entity.position.y === first.y &&
      bot.entity.position.distanceTo(first.offset(.5,0,.5)) <= .8) {
    // Struck again meanwhile, he runs from where he is.
    try { await settle(bot,first.offset(.5,0,.5),signal) } catch (error) { if (signal.aborted || error.message !== 'health-dropped') throw error }
  }
  const beside = danger === true && bot.entity.position.y === first.y && bot.entity.position.distanceTo(first.offset(.5,0,.5)) <= .9
  if (!ready(bot) || !beside && !bot.entity.position.floored().equals(first)) throw Error('start-mismatch')
  let i = 0, careful = 0, nudges = 0 // Until which place he takes one step at a time, and how often the server put him back.
  while (i < path.length-1) {
    signal.throwIfAborted()
    if (halted() || danger === true && ahead(path[i+1])) return {steps:i,halted:true}
    const [x,y,z] = path[i], next = path[i+1], change = next[1]-y
    const up = danger === true ? flight(bot,path.slice(i)) : 0
    if (up > 2 && path.slice(i,i+up+1).some(p => p[1] !== y)) { // Up the stairs. On level ground he glides.
      // A blow while he lines up does not stop him either.
      try { await center(bot,signal) } catch (error) { if (signal.aborted || error.message !== 'health-dropped') throw error }
      if (!bot.entity.position.floored().equals(new Vec3(x,y,z))) throw Error('start-mismatch')
      i += await flee(bot,path.slice(i,i+up+1),signal,ahead)
      if (bot.entity.position.floored().equals(new Vec3(x,y,z))) throw Error('stalled')
      continue
    }
    // Stairs in one go, around corners too. Where that is not safe, or did not work, he takes them step by step.
    // With something behind him he runs on level ground as well, whatever hits him.
    if (i >= careful && (danger === true || path.slice(i,i+4).some(p => p[1] !== y))) {
      try {
        const done = await glide(bot,{path:path.slice(i),run:danger === true},signal,step => halted() || danger === true && ahead(step))
        i += done.completed
        if (done.halted) return {steps:i,halted:true}
        careful = i+1
        continue
      } catch (error) {
        if (signal.aborted || ['health-dropped','start-mismatch'].includes(error.message)) throw error
        for (let still=0,ticks=0;still<3 && ticks<40;ticks++) {
          await bot.waitForTicks(1)
          still = bot.entity.onGround && Math.hypot(bot.entity.velocity.x,bot.entity.velocity.z) < .01 ? still+1 : 0
        }
        const here = bot.entity.position.floored(), at = path.findIndex(p => here.equals(new Vec3(...p)))
        if (at < 0) throw error
        i = at
        // Rounding lets him slip into a step now and then. He backs out of it and runs on.
        if (error.message === 'server-correction' && ++nudges <= 4) await center(bot,signal)
        else careful = error.message === 'unsafe-ledge' ? i+1 : path.length
        continue
      }
    }
    if (change) {
      await center(bot,signal)
      const way = Object.keys(ways).find(k => ways[k][0] === next[0]-x && ways[k][1] === next[2]-z)
      await elevation(bot,change > 0 ? 'up' : 'down',way,signal,false,1,2)
      i++
      continue
    }
    let end = i+1
    while (end < path.length-1 && path[end+1][1] === y && end-i < 8) end++
    const moved = await navigate(bot,{path:path.slice(i,end+1).map(p => [p[0],p[2]]),y,extended:true},signal,halted)
    if (moved.obstructed) throw Error('terrain-obstruction')
    i += moved.steps
    if (moved.halted) return {steps:i,halted:true}
  }
  return {steps:i}
}

// The open space he is in, so that breaking through to another one is noticed.
function around(bot) {
  const start = bot.entity.position.floored(), found = new Set([start.toString()]), queue = [start]
  for (let i=0;i<queue.length && i<2000;i++) for (const [x,y,z] of six) {
    const q = queue[i].offset(x,y,z)
    if (found.has(q.toString()) || Math.max(Math.abs(q.x-start.x),Math.abs(q.y-start.y),Math.abs(q.z-start.z)) > 7 || !free(read(bot,q))) continue
    found.add(q.toString())
    queue.push(q)
  }
  return found
}

// Sand or gravel on top of this place, which comes down when it goes.
const tall = 12
function pile(bot, p) {
  const found = []
  for (let q=p.offset(0,1,0); found.length <= tall && falls(read(bot,q)); q=q.offset(0,1,0)) found.push(q)
  return found
}
// A whole block to stand on. Sand and gravel only when they lie on something that does not fall.
function firm(bot, p) {
  if (classify(read(bot,p),'floor') !== 'clear') return false
  let q = p
  for (let n=0; falls(read(bot,q)); q=q.offset(0,-1,0)) if (++n > 4) return false
  return q.equals(p) || classify(read(bot,q),'floor') === 'clear'
}

// Why this block must stay, or null when it may go. When he clears a way he may take what falls down after it, and then all of that is judged too.
// With `patch` the hole is closed again right away, so a floor may go too.
// With `breach` a cave behind it is what he is after.
function objection(bot, p, own, clearing=false, patch=false, breach=false) {
  const b = read(bot,p)
  if (!b) return 'unknown'
  if (free(b)) return null
  if (!is('rock',b) && !ore(b) && !(clearing && falls(b))) return falls(b) ? 'falls' : 'strange'
  // Someone may walk there. While a heap comes down it is open above too, but that was judged before he began.
  if (!patch && clearing !== 'begun' && free(read(bot,p.offset(0,1,0))) && free(read(bot,p.offset(0,2,0))) && !corner(bot,p.offset(0,1,0))) return 'floor'
  const heap = pile(bot,p)
  if (heap.length && (!clearing || heap.length > tall)) return 'falls'
  for (const part of [p,...heap]) for (const d of six) {
    const q = part.offset(...d), n = read(bot,q)
    if (!n) return 'unknown'
    if (wet(n)) return n.name.includes('lava') ? 'lava' : is('hazard',n) ? 'hazard' : 'water'
    if (free(n) && !own.has(q.toString()) && !breach) return 'cave'
  }
  return null
}

// Dirt, clay and the like. The game's own data says which blocks a shovel is made for, also for blocks of a mod.
const soft = b => b.material === 'mineable/shovel'

// A shovel for soft ground, or something that does not wear out. Never a pickaxe.
async function spade(bot) {
  const items = bot.inventory.items()
  const tool = items.filter(i => i.name.endsWith('_shovel') && !i.enchants?.length && usable(i)).sort(cheap)[0] ?? items.find(i => !i.maxDurability)
  if (!tool) { if (bot.heldItem) await bot.unequip('hand') }
  else if (bot.heldItem?.slot !== tool.slot) await bot.equip(tool,'hand')
}

// Dig, and when the tool breaks wait until he knows. The server knows at once. With a tool that is gone the next block would not break.
async function strike(bot, b) {
  await bot.dig(b,true)
  const tool = bot.heldItem
  if (!tool?.maxDurability || left(tool) > 1) return
  for (let ticks=0;ticks<20 && bot.heldItem?.slot === tool.slot && bot.heldItem.name === tool.name;ticks++) await bot.waitForTicks(1)
}

// Dig one block. Return 'dug', or why not.
// Where to look to hit this block. Up in the corner of a tunnel only its underside shows.
function look(bot, p, refused=[]) {
  const aim = sideAim(bot,p,refused), eye = bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0)
  if (aim.point) return aim
  // Of a block in the floor beside him only the top shows.
  if (p.y < bot.entity.position.y-.5) {
    for (const x of [.5,.2,.8]) for (const z of [.5,.2,.8]) {
      const point = p.offset(x,.99,z), way = point.minus(eye)
      if (!refused.some(r => r.equals(point)) && way.norm() <= 4 && bot.world?.raycast(eye,way.normalize(),4)?.position?.equals(p)) return {point}
    }
  }
  if (p.y < eye.y) return aim
  for (const x of [.5,.2,.8]) for (const z of [.5,.2,.8]) {
    const point = p.offset(x,.01,z), way = point.minus(eye)
    if (!refused.some(r => r.equals(point)) && way.norm() <= 4 && bot.world?.raycast(eye,way.normalize(),4)?.position?.equals(p)) return {point}
  }
  return aim
}
async function cut(bot, p, own, signal, clearing=false, patch=false, breach=false) {
  // In the Nether other rules hold, and whoever asks has judged by them.
  const why = breach === 'judged' ? null : objection(bot,p,own,clearing,patch,breach), b = read(bot,p)
  if (why) return why
  if (free(b)) return 'dug'
  if (soft(b)) await spade(bot)
  else {
    const picks = pickaxes(bot).filter(usable), tool = choose(picks.filter(i => b.canHarvest(i.type)))
    if (!picks.length) return 'worn'
    if (!tool) return 'hard'
    if (fine(tool) && !ore(b)) return 'worn'
    if (bot.heldItem?.slot !== tool.slot) await bot.equip(tool,'hand')
  }
  const refused = []
  let aim = look(bot,p)
  if (!aim.point || !bot.canDigBlock(b)) return 'hidden'
  await bot.lookAt(aim.point,true)
  while (!bot.blockAtCursor(4)?.position.equals(p) && refused.push(aim.point) < 6 && (aim = look(bot,p,refused)).point) await bot.lookAt(aim.point,true)
  signal.throwIfAborted()
  if (!bot.blockAtCursor(4)?.position.equals(p)) return 'hidden'
  const stop = () => bot.stopDigging()
  signal.addEventListener('abort',stop,{once:true})
  bot.on('health',stop)
  try { await strike(bot,b) } catch { return 'stopped' } finally { signal.removeEventListener('abort',stop); bot.off('health',stop) }
  if (!free(read(bot,p)) && !(clearing && falls(read(bot,p)))) return 'stopped'
  own.add(p.toString())
  return 'dug'
}

// Dig `cells` as a level way two blocks high and walk along it, or take the `ores` within arm's reach of here.
// Wait until nothing is coming down here any more. Return whether all `parts` stayed free.
async function settled(bot, head, signal, parts=[head,head.offset(0,-1,0)]) {
  const calm = () => (!falls(read(bot,head.offset(0,1,0))) || !free(read(bot,head))) && !Object.values(bot.entities ?? {}).some(e =>
    e.name === 'falling_block' && Math.floor(e.position.x) === head.x && Math.floor(e.position.z) === head.z && e.position.y > head.y-2)
  for (let still=0,ticks=0;still<6 && ticks<80;ticks++) {
    signal.throwIfAborted()
    await bot.waitForTicks(1)
    still = calm() ? still+1 : 0
  }
  return parts.every(p => free(read(bot,p)))
}

// Sand or gravel has come down on him, and he cannot breathe. He digs himself free.
// One block at his feet is enough: he cannot walk out of it.
const buried = bot => !!bot.entity?.position && [.07,bot.entity.eyeHeight || 1.62].some(h => falls(read(bot,bot.entity.position.offset(0,h,0).floored())))
async function unbury(bot, signal) {
  let dug = 0
  if (!buried(bot)) return dug
  for (let still=0,ticks=0;still<8 && ticks<600 && dug<40;ticks++) {
    signal.throwIfAborted()
    const feet = bot.entity.position.offset(0,.07,0).floored(), p = [feet.offset(0,1,0),feet].find(q => falls(read(bot,q)))
    if (!p) { still++; await bot.waitForTicks(1); continue }
    still = 0
    await spade(bot)
    try { await strike(bot,read(bot,p)); dug++ } catch { await bot.waitForTicks(2) }
  }
  return dug
}

// What he closes a hole in the floor with: the rubble he has most of. Nothing that falls.
const filler = bot => bot.inventory.items().filter(i => is('rubble',i) && !falls(i)).sort((a,b) => b.count-a.count)[0]
// Where a block for this hole can hold: the far side, the other sides, then the bottom. Never something that opens when it is touched.
function holds(bot, p, here) {
  const far = [Math.sign(p.x-here.x),0,Math.sign(p.z-here.z)]
  return [far,...six.filter(d => d[1] <= 0 && d.join() !== far.join()).sort((a,b) => b[1]-a[1])].map(d => new Vec3(...d))
    .filter(d => { const b = read(bot,p.plus(d)); return solid(b) && (is('rock',b) || is('rubble',b) || ore(b)) && !p.plus(d).equals(here) })
}
// Ore that is part of a floor may go when he can close the hole: beside his feet, or the next step up.
const patchable = (bot, p, own, here) => [-1,0].includes(p.y-here.y) && ore(read(bot,p)) && is('open',read(bot,p.offset(0,1,0))) &&
  !!filler(bot) && holds(bot,p,here).length > 0 && objection(bot,p,own) === 'floor'

// What fell into a hole beside him cannot be picked up from above. He steps in and out again.
async function fetch(bot, hole, signal) {
  const here = bot.entity.position.floored(), way = Object.keys(ways).find(k => here.x+ways[k][0] === hole.x && here.z+ways[k][1] === hole.z)
  const back = Object.keys(ways).find(k => ways[k][0] === -ways[way][0] && ways[k][1] === -ways[way][1])
  const lies = () => Object.values(bot.entities ?? {}).some(e => e.name === 'item' && e.position && e.position.floored().equals(hole))
  if (!lies() || !firm(bot,hole.offset(0,-1,0)) || !clear(bot,hole,here,true)) return
  await center(bot,signal)
  await elevation(bot,'down',way,signal,true)
  for (let ticks=0; ticks<20 && lies(); ticks++) await bot.waitForTicks(1)
  await center(bot,signal)
  await elevation(bot,'up',back,signal,true)
  await center(bot,signal)
}

// Whether what he digs here would fall into a cave, out of reach: down, or for rare ore also to the side.
function loses(bot, p, own) {
  const {wants,precious} = current().policy.mine, name = read(bot,p).name
  const common = Object.keys(wants).some(n => !precious.includes(n) && name.endsWith(n.replace('raw_','')+'_ore'))
  return six.some(d => d[1] <= 0 && (d[1] < 0 || !common) && free(read(bot,p.offset(...d))) && !own.has(p.offset(...d).toString()))
}

// Put rubble where the ore was. Return whether the floor is whole again.
async function mend(bot, hole, signal) {
  for (let tries=0; tries<2; tries++) for (const d of holds(bot,hole,bot.entity.position.floored())) {
    signal.throwIfAborted()
    if (!free(read(bot,hole))) return true
    const item = filler(bot)
    if (!item) return false
    if (bot.heldItem?.slot !== item.slot) await bot.equip(item,'hand')
    const wall = hole.plus(d)
    await bot.lookAt(wall.offset(.5,.5,.5).minus(d.scaled(.5)),true)
    try { await bot.placeBlock(read(bot,wall),d.scaled(-1)) } catch { /* Judged by the block below. */ }
    await bot._syncWindow?.(bot.inventory)
    if (classify(read(bot,hole),'floor') === 'clear') return true
    await bot.waitForTicks(5)
  }
  return false
}

// Whether somebody stands in this place. What lies about there does not count.
const taken = (bot, hole) => Object.values(bot.entities).some(e => {
  if (e === bot.entity || !e.position || ['object','orb','other','projectile'].includes(e.type)) return false
  const {x,y,z} = e.position, reach = .5+(e.width ?? .6)/2
  return Math.abs(x-hole.x-.5) < reach && Math.abs(z-hole.z-.5) < reach && y < hole.y+1 && y+(e.height ?? 1.8) > hole.y
})
// Close the way beside him with rubble, so that nothing comes after him, also on stairs. With `step` only one block goes there, to climb on. Return whether it is closed.
async function plug(bot, {cell,step}, signal) {
  if (!point(cell)) throw Error('invalid-command')
  const here = bot.entity.position.floored(), gap = new Vec3(...cell)
  if (!ready(bot) || gap.y !== here.y || Math.abs(gap.x-here.x)+Math.abs(gap.z-here.z) !== 1) throw Error('start-mismatch')
  // Up to where he can jump. Where it is higher than that, the rest is out of reach for what walks.
  for (let h=0;h<(step === true ? 1 : 4);h++) {
    const hole = gap.offset(0,h,0)
    if (h > 1 && !free(read(bot,here.offset(0,h,0)))) break // Nothing gets to him over there.
    for (let tries=0;tries<2 && free(read(bot,hole));tries++) {
      signal.throwIfAborted()
      const item = filler(bot)
      // Nothing can be put where somebody stands, and every try costs time with something at his heels.
      if (!item || taken(bot,hole)) return false
      if (bot.heldItem?.slot !== item.slot) await bot.equip(item,'hand')
      const d = [[0,-1,0],...six].map(n => new Vec3(...n)).find(n => solid(read(bot,hole.plus(n))) && !hole.plus(n).equals(here))
      if (!d) return false
      await bot.lookAt(hole.plus(d).offset(.5,.5,.5).minus(d.scaled(.5)),true)
      try { await bot.placeBlock(read(bot,hole.plus(d)),d.scaled(-1)) } catch { /* Judged by the block below. */ }
      await bot._syncWindow?.(bot.inventory)
    }
    if (free(read(bot,hole))) return false
  }
  return true
}

// A cell one block lower than where he stands is a step of stairs, three blocks high so that he can climb back.
async function delve(bot, {cells=[],ores=[],breach=false}, signal, halted=() => false) {
  if (![cells,ores].every(l => Array.isArray(l) && l.every(point)) || cells.length > 8 || ores.length > 8 || !cells.length === !ores.length) throw Error('invalid-command')
  if (!ready(bot) || !bot.inventory.emptySlotCount()) throw Error('harvest-precondition')
  await center(bot,signal)
  const own = around(bot), health = bot.health
  let steps = 0, cuts = 0, why = null
  const taken = [], left = [] // Ore he got, and holes in the floor that he could not close.
  for (const target of ores.map(p => new Vec3(...p))) {
    signal.throwIfAborted()
    if (halted() || bot.health < health) { why = 'stopped'; break }
    const here = bot.entity.position.floored(), beside = Math.abs(target.x-here.x)+Math.abs(target.z-here.z), up = target.y-here.y
    if (!ore(read(bot,target)) || !(beside === 1 && up >= -1 && up <= 2 || beside === 0 && up >= 2 && up <= 3)) { why = 'hidden'; continue }
    const patch = beside === 1 && patchable(bot,target,own,here)
    if (up === -1 && !patch) { why = 'floor'; continue }
    if (breach === true && loses(bot,target,own)) { why = 'cave'; continue }
    let result = await cut(bot,target,own,signal,false,patch,breach === true)
    if (patch && free(read(bot,target))) {
      // The hole is closed before anything else, also when somebody calls.
      await bot.waitForTicks(12)
      if (up === -1) await fetch(bot,target,signal)
      if (!await mend(bot,target,signal)) left.push(at(target))
    }
    // Up in the corner of a tunnel the block below it is in the way.
    if (result === 'hidden' && beside === 1 && up === 2 && await cut(bot,target.offset(0,-1,0),own,signal,false,false,breach === true) === 'dug') result = await cut(bot,target,own,signal,false,false,breach === true)
    if (result === 'dug') { cuts++; taken.push(at(target)) } else why = result
  }
  for (const cell of cells.map(p => new Vec3(...p))) {
    signal.throwIfAborted()
    if (halted() || bot.health < health) { why = 'stopped'; break }
    const here = bot.entity.position.floored()
    const down = here.y-cell.y
    if (![0,1].includes(down) || Math.abs(cell.x-here.x)+Math.abs(cell.z-here.z) !== 1) throw Error('invalid-command')
    if (!firm(bot,cell.offset(0,-1,0))) { why = 'floor'; break }
    // Judge both blocks before the first one goes.
    const head = cell.offset(0,1+down,0), heap = pile(bot,head), parts = down ? [head,cell.offset(0,1,0),cell] : [head,cell]
    for (const p of parts) why ??= objection(bot,p,own,true,false,breach === true)
    if (!why) for (const p of heap) own.add(p.toString())
    // He stands one step back and takes what comes down, until nothing does.
    for (let turns=heap.length+3; !why;) {
      const p = parts.find(q => !free(read(bot,q)))
      if (!p) { if (!heap.length || await settled(bot,head,signal,parts)) break; continue }
      if (halted() || bot.health < health) { why = 'stopped'; break }
      if (!turns--) { why = 'falls'; break }
      const result = await cut(bot,p,own,signal,'begun',false,breach === true)
      if (result === 'dug') cuts++; else why = result
      if (heap.length) await settled(bot,head,signal,parts)
    }
    if (why) break
    await bot.waitForTicks(6)
    await center(bot,signal)
    if (down) await elevation(bot,'down',Object.keys(ways).find(k => ways[k][0] === cell.x-here.x && ways[k][1] === cell.z-here.z),signal,false,1,2)
    else if ((await navigate(bot,{path:[[here.x,here.z],[cell.x,cell.z]],y:here.y,extended:true},signal)).obstructed) throw Error('terrain-obstruction')
    steps++
    if (cuts > 20) break // Heaps take time. The rest is for the next order.
  }
  await bot.waitForTicks(12) // What falls can be picked up after half a second.
  await bot._syncWindow?.(bot.inventory)
  return {steps,cuts,taken,...(left.length ? {open:left} : {}),...(why ? {why} : {})}
}

const solid = b => b?.boundingBox === 'block' && b.shapes?.length === 1 && b.shapes[0].join() === '0,0,0,1,1,1'

// Where a torch can go, as the cell and the direction it points in: on a side wall of the passage, then on the floor.
// The rock at the end of a tunnel comes last, because it is dug away next. Ore is no place for a torch either.
function brackets(bot, here) {
  const head = here.offset(0,1,0), wall = ([x,z]) => { const b = read(bot,head.offset(x,0,z)); return solid(b) && !ore(b) }
  const walls = axes.filter(wall), side = ([x,z]) => wall([-x,-z])
  const on = ([x,z]) => [head,new Vec3(-x,0,-z)]
  return [...walls.filter(side).map(on),[here,new Vec3(0,1,0)],...walls.filter(d => !side(d)).map(on)]
}

async function torch(bot, signal) {
  const item = bot.inventory.items().find(i => i.name === 'torch'), here = bot.entity.position.floored()
  if (!ready(bot) || !item) throw Error('harvest-precondition')
  await center(bot,signal)
  for (const [cell,face] of brackets(bot,here)) {
    const wall = cell.minus(face)
    if (!is('open',read(bot,cell)) || !solid(read(bot,wall))) continue
    signal.throwIfAborted()
    if (bot.heldItem?.name !== 'torch') await bot.equip(bot.inventory.items().find(i => i.name === 'torch'),'hand')
    await bot.lookAt(wall.offset(.5,.5,.5).plus(face.scaled(.5)),true)
    try { await bot.placeBlock(read(bot,wall),face) } catch { /* Judged by the block below. */ }
    await bot._syncWindow?.(bot.inventory)
    if (/torch$/.test(read(bot,cell)?.name ?? '')) return true
  }
  return false
}

// Throw things away along an open stretch, so that they do not come straight back.
async function shed(bot, {items}, signal) {
  const wanted = Object.entries(items ?? {})
  if (!wanted.length || !wanted.every(([name,n]) => is('rubble',{name}) && Number.isInteger(n) && n > 0)) throw Error('invalid-command')
  if (!ready(bot)) throw Error('harvest-precondition')
  const head = bot.entity.position.floored().offset(0,1,0)
  const far = ([x,z]) => { let n = 0; while (n < 6 && free(read(bot,head.offset(x*(n+1),0,z*(n+1))))) n++; return n }
  const way = [...axes].sort((a,b) => far(b)-far(a))[0]
  if (far(way) < 3) throw Error('no-sight')
  await bot.look(Math.atan2(-way[0],-way[1]),0,true)
  await bot.waitForTicks(2)
  const gone = {}, count = name => bot.inventory.items().filter(i => i.name === name).reduce((n,i) => n+i.count,0)
  for (const [name,n] of wanted) {
    signal.throwIfAborted()
    const before = count(name)
    if (!before) continue
    await bot.toss(bot.registry.itemsByName[name].id,null,Math.min(n,before))
    await bot._syncWindow?.(bot.inventory)
    if (before > count(name)) gone[name] = before-count(name)
  }
  return gone
}
module.exports = {tame, barriers, plug, corner, buried, unbury, light, firm, niche, below, brackets, soft, spade, prospect, open, flight, objection, around, tread, delve, torch, shed,choose,look,cut}
