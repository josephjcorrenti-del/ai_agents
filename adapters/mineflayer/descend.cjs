'use strict'
// Get down from a tree: walk over the crown to a good place, then cut the leaves under his feet and drop.
const {Vec3} = require('vec3')
const {classify} = require('./terrain.cjs')
const {is,current} = require('./knowledge.cjs')
const {aim} = require('./station.cjs')
const {wild} = require('./trim.cjs')
const {leads,thin} = require('./swim.cjs')
const near = 60 // Places on the crown to look at.
const deepest = 5 // Blocks he may fall at once. More than `soft` hurts, by one for each block.
const soft = 3
const least = 10 // Health to keep.
const sides = [[1,0],[-1,0],[0,1],[0,-1]]
const read = (bot,p) => bot.blockAt(p,false)
const treed = (bot,p) => ['leaves','log'].some(group => is(group,read(bot,p.offset(0,-1,0)) ?? {}))
const at = bot => (x,y,z) => bot.blockAt(new Vec3(x,y,z),false)
// A ripe pumpkin or melon under his feet, with ground below it. Stems on farmland all around can hold him on top of it.
const fruit = (bot,p) => Object.values(current().crops).some(rule => rule.stem && require('./crops.cjs').state(bot,rule,p) === 'ripe') &&
  classify(read(bot,p.offset(0,-1,0)),'floor') === 'clear'
const ground = (bot,p) => classify(read(bot,p.offset(0,-1,0)),'floor') === 'clear' && !treed(bot,p) && leads(at(bot),p.x,p.y,p.z) &&
  !sides.some(([x,z]) => [-1,0,1].some(h => is('hazard',read(bot,p.offset(x,h,z)))))

// What to cut from here to stand on the ground, from top to bottom, and how much the falls hurt. Null when it does not work.
function shaft(bot, from) {
  const cuts = []
  let p = from, hurt = 0
  while (!ground(bot,p)) {
    const leaf = p.offset(0,-1,0)
    if (!wild(read(bot,leaf))) return null // The trunk, or leaves that somebody has put there.
    let q = leaf
    while (p.y-q.y <= deepest && thin(read(bot,q.offset(0,-1,0)))) q = q.offset(0,-1,0)
    if (p.y-q.y > deepest) return null
    hurt += Math.max(0,p.y-q.y-soft)
    cuts.push(leaf)
    p = q
  }
  return {cuts,hurt,end:p}
}

// The best place on the crown: a short walk, and no fall that hurts if there is a choice. Null when he is not on a tree.
function plan(bot) {
  const here = bot.entity.position.floored()
  if (!treed(bot,here)) return null
  const queue = [[here,null,0]], seen = new Set([here.toString()])
  const free = p => thin(read(bot,p)), firm = p => read(bot,p)?.boundingBox === 'block' && !is('hazard',read(bot,p))
  let best
  while (queue.length) {
    const node = queue.shift(), [p,,far] = node, way = shaft(bot,p), cost = way && far+way.cuts.length+8*way.hurt
    if (way && bot.health-way.hurt >= least && (!best || cost < best.cost)) {
      const steps = []
      for (let n=node;n[1];n=n[1]) steps.unshift(n[0])
      best = {...way,steps,cost}
    }
    if (seen.size >= near || !treed(bot,p)) continue
    for (const [x,z] of sides) {
      // One block up, or down by as much as does not hurt.
      const beside = p.offset(x,0,z), next = [0,1,-1,-2,-3].map(h => beside.offset(0,h,0)).find(q => firm(q.offset(0,-1,0)) &&
        (q.y <= p.y || free(p.offset(0,2,0))) && Array.from({length:Math.max(p.y-q.y,0)+2},(_,h) => q.offset(0,h,0)).every(free))
      if (!next || seen.has(next.toString())) continue
      seen.add(next.toString())
      queue.push([next,node,far+1])
    }
  }
  return best
}

// Returns how many blocks up he went, so less than 0. Null when he is neither on a tree nor on a fruit.
async function descend(bot, signal) {
  const here = bot.entity.position.floored(), before = bot.entity.position.y
  const way = fruit(bot,here.offset(0,-1,0)) ? {steps:[],cuts:[here.offset(0,-1,0)],end:here.offset(0,-1,0)} : plan(bot)
  if (way === null) return null
  if (!way) throw Error('no-way-down')
  const step = async (p, close) => {
    const goal = p.offset(.5,0,.5)
    for (let tick=0;;tick++) {
      signal.throwIfAborted()
      const {x,y,z} = bot.entity.position, left = Math.hypot(goal.x-x,goal.z-z)
      if (left < close && bot.entity.onGround && y === p.y) break
      if (tick > 80 || y < p.y-1.2) throw Error('stalled')
      await bot.look(Math.atan2(x-goal.x,z-goal.z),0,true)
      // Slowly over the last bit, so that he does not run past it. Sneaking in a vine would hold him there, off the ground.
      const slow = y === p.y && left < .5, vine = read(bot,bot.entity.position.floored())?.name === 'vine'
      bot.setControlState('sneak',slow && !vine)
      bot.setControlState('forward',left >= close && (!slow || !vine || tick%3 === 0))
      bot.setControlState('jump',goal.y > y+.5 && bot.entity.onGround)
      await bot.waitForTicks(1)
    }
    bot.clearControlStates()
    await bot.waitForTicks(4)
  }
  try {
    for (const p of way.steps) await step(p,.2)
    if (way.cuts.length) await step(way.cuts[0].offset(0,1,0),.15)
    for (const [n,p] of way.cuts.entries()) {
      signal.throwIfAborted()
      const point = (wild(read(bot,p)) || fruit(bot,p)) && aim(bot,p), floor = (way.cuts[n+1] ?? way.end.offset(0,-1,0)).y+1
      if (!point) throw Error('no-sight')
      await bot.lookAt(point,true)
      await bot.dig(read(bot,p),'ignore')
      for (let tick=0;!(bot.entity.onGround && bot.entity.position.y === floor);tick++) {
        if (tick > 100) throw Error('stalled')
        await bot.waitForTicks(1)
      }
    }
  } finally { bot.clearControlStates() }
  return bot.entity.position.y-before
}

// A pumpkin or melon may grow in the very place where he stands. Then no step works until he has picked it. Returns whether that was so.
async function pick(bot, signal) {
  const here = bot.entity.position.floored()
  if (!fruit(bot,here)) return false
  const point = aim(bot,here)
  if (!point) throw Error('no-sight')
  await bot.lookAt(point,true)
  signal.throwIfAborted()
  await bot.dig(read(bot,here),'ignore')
  for (let tick=0;!bot.entity.onGround;tick++) {
    if (tick > 40) throw Error('stalled')
    await bot.waitForTicks(1)
  }
  return true
}
module.exports = {descend, pick, plan, shaft}
