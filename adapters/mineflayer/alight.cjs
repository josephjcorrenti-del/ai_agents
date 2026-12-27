'use strict'
// Step down from a chest, a bed or a slab. On top of one the feet are between two blocks, where no other movement can begin.
const {Vec3} = require('vec3')
const {classify, sunken} = require('./terrain.cjs')
const {is} = require('./knowledge.cjs')
const sides = [[0,-1],[1,0],[0,1],[-1,0]]
const longest = 5 // Steps over things of the same kind, such as a row of chests.
const part = y => y-Math.floor(y)

function perched(bot) {
  const {y} = bot.entity.position, over = part(y)
  // Farmland and paths are a sixteenth lower than a full block. He walks on those.
  return bot.entity.onGround === true && over > .001 && over < .999 && Math.abs(over-15/16) > .001
}

// The shortest way to firm ground beside it: the cells to cross, and the one to stand in at the end.
function wayDown(bot) {
  const here = bot.entity.position, over = part(here.y), y = Math.floor(here.y), first = new Vec3(Math.floor(here.x),y,Math.floor(here.z))
  const read = p => bot.blockAt(p,false), free = p => ['feet','head'].every(layer => classify(read(p),layer) !== 'blocked')
  const landing = p => [...(over >= .4 ? [1] : []),0,-1].map(h => p.offset(0,h,0)).find(q => {
    const floor = read(q.offset(0,-1,0))
    return (classify(floor,'floor') === 'clear' || sunken(floor) && !is('trampled',floor)) &&
      // The body comes in from above.
      Array.from({length:y+3-q.y},(_,h) => q.offset(0,h,0)).every(free) &&
      !sides.some(([x,z]) => [-1,0,1].some(h => is('hazard',read(q.offset(x,h,z)))))
  })
  const top = p => Math.max(0,...(read(p)?.shapes ?? []).map(s => s[4]))
  const level = p => read(p)?.boundingBox === 'block' && !is('hazard',read(p)) && Math.abs(top(p)-over) < .5 && free(p.offset(0,1,0)) && free(p.offset(0,2,0))
  const seen = new Set([first.toString()]), queue = [[first]]
  while (queue.length) {
    const path = queue.shift()
    for (const [x,z] of sides) {
      const p = path.at(-1).offset(x,0,z), end = landing(p)
      if (end) return [...path.slice(1),end]
      if (path.length >= longest || seen.has(p.toString()) || !level(p)) continue
      seen.add(p.toString())
      queue.push([...path,p])
    }
  }
  return null
}

async function alight(bot, signal) {
  if (bot.currentWindow || !bot.entity.onGround) throw Error('unstable-start')
  if (!perched(bot)) return 0
  const path = wayDown(bot)
  if (!path) throw Error('terrain-obstruction')
  try {
    for (const [i,p] of path.entries()) {
      const middle = p.offset(.5,0,.5), last = i === path.length-1
      const off = () => Math.hypot(middle.x-bot.entity.position.x,middle.z-bot.entity.position.z)
      for (let tick=0;off() > .2 || last && !bot.entity.onGround;tick++) {
        signal.throwIfAborted()
        if (tick > 60) throw Error('stalled')
        const {x,y,z} = bot.entity.position
        if (y < path.at(-1).y-1.2) throw Error('route-changed')
        await bot.look(Math.atan2(x-middle.x,z-middle.z),0,true)
        // Slowly over the last bit, so that he does not run past it.
        bot.setControlState('sneak',last && off() < .5 && y < Math.floor(y)+.001)
        bot.setControlState('forward',off() > .2)
        await bot.waitForTicks(1)
      }
    }
  } finally { bot.clearControlStates() }
  for (let tick=0;tick<20 && (tick < 4 || !bot.entity.onGround);tick++) await bot.waitForTicks(1)
  if (perched(bot)) throw Error('outside-tolerance')
  return path.length
}
module.exports = {alight, perched, wayDown}
