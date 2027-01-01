'use strict'
// Cross still water in a straight line on the surface, from one bank to the other.
const {Vec3} = require('vec3')
const {classify} = require('./terrain.cjs')
const {is} = require('./knowledge.cjs')
const axes = {west:[-1,0],east:[1,0],north:[0,-1],south:[0,1]}
const most = 16
const longest = 32 // One leg over open water. Everything on the way is loaded and checked first.
// Water plants grow in still water only, and he swims through them.
const water = b => is('water_plant',b) || b?.name === 'water' && !Number(b.getProperties?.()?.level ?? 0)

// No current and no edge nearby. The sea may spill into a ravine, and the current near such a fall is stronger than he is.
function calm(at, x, y, z, reach) {
  for (let dx=-reach;dx<=reach;dx++) for (let dz=-reach;dz<=reach;dz++) {
    const block = at(x+dx,y,z+dz)
    if (!block || is('open',block) || block.name === 'water' && !water(block)) return false
  }
  return true
}

// Every cell must be open water of one level, with a sound bank at both ends.
function crossing(bot, start, [dx,dz], cells, rise) {
  const at = (n,y) => bot.blockAt(start.offset(dx*n,y,dz*n),false)
  const top = rise // The water block below the landing, relative to the starting feet.
  for (let n=1;n<=cells;n++) {
    if (!water(at(n,top-1)) || !calm((x,y,z) => bot.blockAt(start.offset(x,y,z),false),dx*n,top-1,dz*n,1) || [0,1,2].some(h => classify(at(n,top+h),'feet') !== 'clear')) return false
    for (let h=2;h<=4;h++) if (is('hazard',at(n,top-h))) return false
  }
  return classify(at(cells+1,top-1),'floor') === 'clear' && [0,1].every(h => !['blocked'].includes(classify(at(cells+1,top+h),'feet')))
}

// Swim through the given points and stop on the last one, which is on land. Returns the ticks used, or null.
async function reach(bot, goals, signal, health) {
  let calm = 0, next = 0
  for (let tick=0;tick<60+goals.length*30;tick++) {
    signal.throwIfAborted()
    if (bot.health < health) throw Error('health-dropped')
    const p = bot.entity.position, last = next === goals.length-1, goal = goals[next]
    const left = Math.hypot(goal.x-p.x,goal.z-p.z)
    if (!last && left < .4) { next++; continue }
    const ashore = last && bot.entity.onGround && p.y === goal.y
    const landed = ashore && left < .15
    await bot.look(Math.atan2(p.x-goal.x,p.z-goal.z),0,true)
    // Hold on in the water, then creep to the middle of the bank.
    bot.setControlState('forward',!landed && (!ashore || tick%2 === 0))
    bot.setControlState('jump',!!bot.entity.isInWater)
    bot.setControlState('sneak',ashore)
    calm = landed ? calm+1 : 0
    if (calm >= 6) { bot.clearControlStates(); return tick }
    await bot.waitForTicks(1)
  }
  bot.clearControlStates()
  return null
}

// Whether he can walk on from a bank, and is not caught on a ledge below a higher one.
const roomy = 24
function leads(at, x, h, z) {
  const queue = [[x,h,z]], seen = new Set([x+','+z])
  while (queue.length && queue.length < roomy*4 && seen.size < roomy) {
    const [a,y,b] = queue.shift()
    for (const [dx,dz] of Object.values(axes)) {
      const c = a+dx, d = b+dz
      if (seen.has(c+','+d)) continue
      const up = [1,0,-1].find(k => classify(at(c,y+k-1,d),'floor') === 'clear' && [0,1].every(n => classify(at(c,y+k+n,d),'feet') !== 'blocked'))
      if (up === undefined) continue
      seen.add(c+','+d)
      queue.push([c,y+up,d])
    }
  }
  return seen.size >= roomy
}

// The shortest way over the surface from where he floats to a bank he can stand on.
// With `to`, the bank nearest to that point instead, as long as it lies ahead.
// Banks that were tried in vain are left out, with everything in line with them: rounding in the
// physics can make a whole edge impossible to climb.
function shore(bot, to=null, tried=new Set()) {
  const here = bot.entity.position.floored()
  let y = here.y
  while (y > here.y-3 && !water(bot.blockAt(here.offset(0,y-here.y,0),false))) y--
  while (water(bot.blockAt(here.offset(0,y-here.y+1,0),false)) && y < here.y+8) y++
  const at = (x,h,z) => bot.blockAt(here.offset(x,y+h-here.y,z),false)
  const far = (a,b) => to ? Math.hypot(here.x+a-to[0],here.z+b-to[1]) : 0
  let best = null, ledge = null, nearest = far(0,0)
  const queue = [[0,0,null]], seen = new Set(['0,0'])
  while (queue.length) {
    const node = queue.shift(), [x,z] = node
    for (const [dx,dz] of Object.values(axes)) {
      const a = x+dx, b = z+dz, key = a+','+b
      if (seen.has(key) || Math.max(Math.abs(a),Math.abs(b)) > 24) continue
      seen.add(key)
      const land = [1,0].find(h => classify(at(a,h-1,b),'floor') === 'clear' && [0,1].every(k => classify(at(a,h+k,b),'feet') !== 'blocked'))
      if (land !== undefined) {
        if (tried.has(edge(here.x+x,here.z+z,dx,dz))) continue
        if (to && far(a,b) >= nearest) continue
        const good = leads(at,a,land,b)
        if (!good && ledge) continue
        if (good) nearest = far(a,b)
        const goals = [here.offset(a+.5,y+land-here.y,b+.5)]
        for (let n=node;n[2];n=n[2]) goals.unshift(here.offset(n[0]+.5,y-here.y,n[1]+.5))
        if (!good) { ledge = goals; continue }
        if (!to) return goals
        best = goals
        continue
      }
      if (water(at(a,0,b)) && calm(at,a,0,b,2) && classify(at(a,1,b),'feet') === 'clear') queue.push([a,b,node])
    }
  }
  return best ?? ledge
}

const edge = (x,z,dx,dz) => dx ? `x${x+(dx > 0)}` : `z${z+(dz > 0)}`

async function swim(bot, plan, signal) {
  const health = bot.health
  if (plan.ashore) {
    if (!afloat(bot)) throw Error('unstable-start')
    let goals = Array.isArray(plan.to) && plan.to.length === 2 && plan.to.every(Number.isFinite) && shore(bot,plan.to) || shore(bot)
    if (!goals) throw Error('swim-failed')
    let ticks = await reach(bot,goals,signal,health)
    const tried = new Set()
    for (let n=0;ticks === null && n < 3 && afloat(bot);n++) {
      const end = goals.at(-1).floored(), last = goals.at(-2)?.floored() ?? bot.entity.position.floored()
      tried.add(edge(last.x,last.z,end.x-last.x,end.z-last.z))
      goals = shore(bot,null,tried)
      if (!goals) break
      ticks = await reach(bot,goals,signal,health)
    }
    if (ticks === null) throw Error('swim-failed')
    return {ashore:true,cells:goals.length,ticks}
  }
  const {direction,cells,rise} = plan
  if (!Object.hasOwn(axes,direction) || !Number.isInteger(cells) || cells < 1 || cells > most || ![0,-1].includes(rise)) throw Error('invalid-command')
  const [dx,dz] = axes[direction], start = bot.entity.position.floored()
  if (!bot.entity.onGround || bot.entity.position.y !== start.y) throw Error('unstable-start')
  if (!crossing(bot,start,[dx,dz],cells,rise)) throw Error('unsafe-ledge')
  const over = Array.from({length:cells},(_,n) => start.offset(dx*(n+1)+.5,rise-1,dz*(n+1)+.5))
  const ticks = await reach(bot,[...over,start.offset(dx*(cells+1)+.5,rise,dz*(cells+1)+.5)],signal,health)
  if (ticks !== null) return {direction,cells,change:rise,ticks}
  // The near bank is better than the middle of the water.
  const goals = bot.entity.isInWater && shore(bot)
  if (goals) await reach(bot,goals,signal,health)
  throw Error('swim-failed')
}
// The y of the water surface to swim on: where he floats, or beside and below the bank he stands on.
function surface(bot) {
  const here = bot.entity.position.floored()
  if (afloat(bot)) {
    let y = here.y
    while (y > here.y-3 && !water(bot.blockAt(here.offset(0,y-here.y,0),false))) y--
    while (y < here.y+8 && water(bot.blockAt(here.offset(0,y+1-here.y,0),false))) y++
    return y
  }
  for (const y of [-1,-2]) for (const [dx,dz] of Object.values(axes)) {
    if (water(bot.blockAt(here.offset(dx,y,dz),false)) && [0,1,2].every(h => h+y+1 < 0 || classify(bot.blockAt(here.offset(dx,y+1+h,dz),false),'feet') === 'clear')) return here.y+y
  }
  return null
}

// Whether someone who falls in here gets out again: to a bank with a way on, or out onto wide water. In a gully neither is there.
const wide = 400
function escapes(bot, x, y, z) {
  const at = (a,h,b) => bot.blockAt(new Vec3(a,y+h,b),false), queue = [[x,z]], seen = new Set([x+','+z])
  while (queue.length) {
    const [c,d] = queue.shift()
    for (const [dx,dz] of Object.values(axes)) {
      const a = c+dx, b = d+dz
      if (seen.has(a+','+b) || Math.max(Math.abs(a-x),Math.abs(b-z)) > 24) continue
      const land = [1,0].find(h => classify(at(a,h-1,b),'floor') === 'clear' && [0,1].every(k => classify(at(a,h+k,b),'feet') !== 'blocked'))
      if (land !== undefined && leads(at,a,land,b)) return true
      if (!water(at(a,0,b)) || !calm(at,a,0,b,1) || classify(at(a,1,b),'feet') !== 'clear') continue
      seen.add(a+','+b)
      if (seen.size >= wide) return true
      queue.push([a,b])
    }
  }
  return false
}

// Air, or a vine to slip through: it only slows him down.
const thin = b => classify(b,'feet') === 'clear' || b?.name === 'vine'

// The water straight below a column that is open from here down, or null. Water breaks a fall from any height.
function below(bot, x, y, z) {
  const at = h => bot.blockAt(new Vec3(x,h,z),false)
  if (![0,1].every(h => thin(at(y+h)))) return null
  let h = y-1
  while (thin(at(h)) && !water(at(h))) h--
  if (!water(at(h)) || !calm((a,k,b) => bot.blockAt(new Vec3(a,k,b),false),x,h,z,1)) return null
  return [1,2,3].some(n => is('hazard',at(h-n)) || at(h-n)?.name === 'bubble_column') ? null : h
}

// Where to jump from: [the steps to the edge, the open column beside it, the water below]. Any whole block will do to stand on, leaves too.
const near = 60
function ledge(bot, to) {
  const here = bot.entity.position.floored(), queue = [[here,null]], seen = new Set([here.toString()]), dry = new Set()
  const firm = p => bot.blockAt(p,false)?.boundingBox === 'block' && !is('hazard',bot.blockAt(p,false))
  const free = p => thin(bot.blockAt(p,false))
  const away = p => Math.hypot(p.x-to[0],p.z-to[1])
  while (queue.length && seen.size < near) {
    const node = queue.shift(), [p] = node
    for (const [dx,dz] of Object.values(axes).sort((a,b) => away(p.offset(a[0],0,a[1]))-away(p.offset(b[0],0,b[1])))) {
      const beside = p.offset(dx,0,dz), key = beside.x+','+beside.z, y = dry.has(key) ? null : below(bot,beside.x,p.y,beside.z)
      if (y !== null && escapes(bot,beside.x,y,beside.z)) {
        const steps = []
        for (let n=node;n[1];n=n[1]) steps.unshift(n[0])
        return [steps,beside,y]
      }
      if (y !== null) dry.add(key)
      // One block up, or down by as much as does not hurt.
      const next = [0,1,-1,-2,-3].map(h => beside.offset(0,h,0)).find(q => firm(q.offset(0,-1,0)) &&
        (q.y <= p.y || free(p.offset(0,2,0))) && Array.from({length:Math.max(p.y-q.y,0)+2},(_,h) => q.offset(0,h,0)).every(free))
      if (!next || seen.has(next.toString())) continue
      seen.add(next.toString())
      queue.push([next,node])
    }
  }
  return null
}

// Go to the edge and drop into the water. He keeps over the open column on the way down, so that nothing catches him.
async function leap(bot, to, signal) {
  const found = bot.entity.onGround && ledge(bot,to), health = bot.health
  if (!found) throw Error('unstable-start')
  const [steps,over] = found
  const towards = async (goal, done, slow) => {
    for (let tick=0;tick<(slow ? 400 : 60);tick++) {
      signal.throwIfAborted()
      if (bot.health < health) throw Error('health-dropped')
      const p = bot.entity.position, left = Math.hypot(goal.x-p.x,goal.z-p.z)
      if (done(left)) return true
      await bot.look(Math.atan2(p.x-goal.x,p.z-goal.z),0,true)
      bot.setControlState('forward',left > .12 && (!slow || tick%3 === 0))
      bot.setControlState('jump',!slow && goal.y > p.y+.5 && bot.entity.onGround)
      await bot.waitForTicks(1)
    }
    return false
  }
  try {
    for (const p of steps) {
      const goal = p.offset(.5,0,.5)
      if (!await towards(goal,left => left < .2 && bot.entity.onGround && Math.abs(bot.entity.position.y-p.y) < .1,false)) throw Error('stalled')
    }
    bot.clearControlStates()
    await bot.waitForTicks(4)
    // From here on nothing stops him: an order or a mob must not leave him halfway.
    if (!await towards(over.offset(.5,0,.5),() => bot.entity.isInWater,true)) throw Error('swim-failed')
  } finally { bot.clearControlStates() }
}

// Swim over open water to a point on it, in or out of sight of land, around whatever lies between.
async function cross(bot, {to}, signal) {
  if (!Array.isArray(to) || to.length !== 2 || !to.every(Number.isSafeInteger)) throw Error('invalid-command')
  let here = bot.entity.position.floored(), y = surface(bot), jumped = false
  // Planned from somewhere else: he was moved in the meantime, such as by a teleport. He has to look around again.
  if (Math.max(Math.abs(to[0]-here.x),Math.abs(to[1]-here.z)) > longest) throw Error('start-mismatch')
  if (y === null) {
    await leap(bot,to,signal)
    jumped = true
    for (let tick=0;tick<60 && bot.entity.velocity.y < -.1;tick++) await bot.waitForTicks(1)
    here = bot.entity.position.floored()
    y = surface(bot)
  }
  if (y === null || !bot.entity.onGround && !afloat(bot)) throw Error('unstable-start')
  const health = bot.health
  const at = (x,h,z) => bot.blockAt(new Vec3(x,y+h,z),false), known = new Map()
  const open = (x,z) => {
    const key = x+','+z
    if (!known.has(key)) known.set(key,water(at(x,0,z)) && calm(at,x,0,z,3) && [1,2].every(h => classify(at(x,h,z),'feet') === 'clear') &&
      [1,2,3].every(h => !is('hazard',at(x,-h,z)) && at(x,-h,z)?.name !== 'bubble_column'))
    return known.get(key)
  }
  let goal = to.join()
  const start = here.x+','+here.z, came = new Map([[start,null]]), queue = [[0,0,here.x,here.z]]
  const score = (x,z) => Math.hypot(to[0]-x,to[1]-z)
  while (queue.length && !came.has(goal) && came.size < 6000) {
    let best = 0
    for (let i=1;i<queue.length;i++) if (queue[i][0] < queue[best][0]) best = i
    const [,far,x,z] = queue.splice(best,1)[0]
    for (let dx=-1;dx<=1;dx++) for (let dz=-1;dz<=1;dz++) {
      const a = x+dx, b = z+dz, key = a+','+b
      // Never past a corner, and off the bank only straight ahead.
      if (came.has(key) || !open(a,b) || dx && dz && (!open(x,b) || !open(a,z))) continue
      if (Math.max(Math.abs(a-here.x),Math.abs(b-here.z)) > longest+4) continue
      came.set(key,[x,z])
      const next = far+Math.hypot(dx,dz)
      queue.push([next+score(a,b),next,a,b])
    }
  }
  if (!came.has(goal)) {
    // Land or ice in the way. Go where the water comes nearest, if that is any nearer than here.
    let nearest = score(here.x,here.z)-3
    for (const key of came.keys()) {
      const [x,z] = key.split(',').map(Number)
      if (key !== start && score(x,z) < nearest) { nearest = score(x,z); goal = key }
    }
    if (goal === to.join() && !jumped) throw Error('no-water-route')
    if (goal === to.join()) return {to:[here.x,here.z],ticks:0,afloat:true} // Down from there is something already.
    to = goal.split(',').map(Number)
  }
  const way = []
  for (let node=to;node;node=came.get(node.join())) way.unshift(new Vec3(node[0]+.5,y,node[1]+.5))
  way.shift()
  // Straight ahead wherever everything beside the line is open too.
  const straight = (a,b) => {
    const far = Math.hypot(b.x-a.x,b.z-a.z)
    for (let n=0;n<=far;n+=.5) for (const dx of [-.6,.6]) for (const dz of [-.6,.6]) {
      if (!open(Math.floor(a.x+(b.x-a.x)*n/(far || 1)+dx),Math.floor(a.z+(b.z-a.z)*n/(far || 1)+dz))) return false
    }
    return true
  }
  let next = 0, best = Infinity, stuck = 0, ticks = 0
  try {
    for (;;ticks++) {
      signal.throwIfAborted()
      if (bot.health < health) throw Error('health-dropped')
      const p = bot.entity.position
      while (next < way.length-1 && (Math.hypot(way[next].x-p.x,way[next].z-p.z) < .5 || bot.entity.isInWater && straight(p,way[next+1]))) { next++; best = Infinity }
      const left = Math.hypot(way[next].x-p.x,way[next].z-p.z)
      if (next === way.length-1 && left < .8 && bot.entity.isInWater) break
      stuck = left < best-.02 ? 0 : stuck+1
      best = Math.min(best,left)
      if (stuck > 60 || ticks > 900) throw Error('swim-failed')
      await bot.look(Math.atan2(p.x-way[next].x,p.z-way[next].z),0,true)
      bot.setControlState('forward',true)
      bot.setControlState('jump',!!bot.entity.isInWater)
      await bot.waitForTicks(1)
    }
  } finally { bot.clearControlStates() }
  return {to,ticks,afloat:true}
}
// In the water, or bobbing just above it.
function afloat(bot) {
  return !!bot.entity.isInWater || !bot.entity.onGround && [0,1,2].some(h => water(bot.blockAt(bot.entity.position.offset(0,-h,0).floored(),false)))
}
module.exports = {swim, cross, afloat, crossing, shore, ledge, leads, thin}
