'use strict'
// Get out of a hole in open ground: cut steps into its side and climb them.
const {classify} = require('./terrain.cjs')
const {is} = require('./knowledge.cjs')
const {elevation} = require('./elevation.cjs')
const {open, tread} = require('./mine.cjs')
const {dig} = require('./shelter.cjs')
const {center} = require('./navigate.cjs')
const small = 48 // Places. Anything bigger is a valley, or a room.
const highest = 6 // Most steps he cuts.
const axes = {north:[0,-1],east:[1,0],south:[0,1],west:[-1,0]}
const sides = Object.values(axes)
const read = (bot,p) => bot.blockAt(p,false)
const free = b => is('open',b) || classify(b,'feet') === 'trial'
const roofed = (bot,p) => { for (let y=2;y<=24;y++) if (read(bot,p.offset(0,y,0))?.boundingBox === 'block') return true; return false }

// The cheapest way out: where to begin, which way, and how many steps. Null when he is not in a pit, undefined when nothing can be cut.
function plan(bot) {
  const here = bot.entity.position.floored(), floor = open(bot,here,small+1)
  if (!floor.length || floor.length > small || floor.some(p => roofed(bot,p))) return null
  const inside = new Set(floor.map(String))
  // Only ground as nature left it. What someone built stays, and nothing may come running or falling in.
  const sound = p => free(read(bot,p)) || is('excavation_stable',read(bot,p))
  const cuts = (p,[x,z]) => [p.offset(0,2,0),p.offset(x,2,z),p.offset(x,1,z)]
  const step = (p,way) => classify(read(bot,p.offset(way[0],0,way[1])),'floor') === 'clear' && cuts(p,way).every(q =>
    sound(q) && !is('falls',read(bot,q.offset(0,1,0))) && [...sides.map(([x,z]) => q.offset(x,0,z)),q.offset(0,1,0)].every(sound))
  // Out is where he can walk on: a place outside the pit with more room than this one.
  const out = p => !inside.has(p.toString()) && [0,1].every(h => free(read(bot,p.offset(0,h,0)))) && !roofed(bot,p) && open(bot,p,small+1).length > small
  let best
  for (const start of floor) for (const [name,way] of Object.entries(axes)) {
    let p = start
    for (let n=1;n<=highest && step(p,way);n++) {
      p = p.offset(way[0],1,way[1])
      if (inside.has(p.toString())) break
      if (!out(p)) continue
      const cost = 6*n+start.distanceTo(here)
      if (!best || cost < best.cost) best = {cost,start,name,way,steps:n,cuts}
      break
    }
  }
  return best
}

// The way to a place in the pit, over its known floor.
function walk(bot, goal) {
  const here = bot.entity.position.floored(), places = new Map(open(bot,here,small+1).map(p => [p.toString(),p])), from = new Map([[here.toString(),null]]), queue = [here]
  for (const p of queue) {
    if (p.equals(goal)) { const path = []; for (let q=p;q;q=from.get(q.toString())) path.unshift([q.x,q.y,q.z]); return path }
    for (const [x,z] of sides) for (const y of [0,1,-1]) {
      const q = p.offset(x,y,z), key = q.toString()
      if (!places.has(key) || from.has(key)) continue
      from.set(key,p)
      queue.push(q)
    }
  }
  return null
}

// Returns how many blocks he climbed, 0 when this is no pit.
async function climb(bot, signal) {
  if (bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' || !bot.entity.onGround || bot.currentWindow) throw Error('unstable-start')
  const way = plan(bot), before = bot.entity.position.y
  if (way === null) return 0
  if (!way) throw Error('shelter-blocked')
  for (let path=walk(bot,way.start);path?.length > 1;path=path.slice(16)) await tread(bot,{path:path.slice(0,17)},signal)
  for (let n=0;n<way.steps;n++) {
    await center(bot,signal)
    const p = bot.entity.position.floored()
    for (const q of way.cuts(p,way.way)) {
      if (free(read(bot,q))) continue
      const dx = p.x-q.x, dz = p.z-q.z
      const points = !dx && !dz ? [.5,.4,.6].map(t => q.offset(t,.01,.5)) : [.5,.1,.9].flatMap(h => [.5,.35,.65].map(t =>
        q.offset(dx ? (dx>0?.99:.01) : t,h,dz ? (dz>0?.99:.01) : t)))
      await dig(bot,q,points,signal)
    }
    await bot.waitForTicks(10)
    await elevation(bot,'up',way.name,signal,true)
  }
  return bot.entity.position.y-before
}
module.exports = {plan, climb}
