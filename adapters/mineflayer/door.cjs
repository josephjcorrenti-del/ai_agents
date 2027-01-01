'use strict'
// Go through a wooden door: open it, walk to the other side and close it behind him. An iron one needs a button, so he leaves that alone.
const {Vec3} = require('vec3')
const {classify} = require('./terrain.cjs')
const {is} = require('./knowledge.cjs')
const dirs = [[1,0],[-1,0],[0,1],[0,-1]]
const read = (bot,p) => bot.blockAt(p,false)
const wooden = block => /_door$/.test(block?.name ?? '') && !/iron/.test(block.name)
const open = block => String(block?.getProperties?.()?.open) === 'true'

async function turn(bot, door, want, signal) {
  if (open(read(bot,door)) === want) return
  const eye = bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0)
  // An open door stands at the side of its place, so he looks for a point where he sees it.
  const spots = [0,1].flatMap(h => [.5,.1,.9].flatMap(x => [.5,.1,.9].map(z => door.offset(x,h+.5,z))))
  const point = spots.find(p => { const way = p.minus(eye), hit = way.norm() < 4.5 && bot.world.raycast(eye,way.normalize(),4.5); return hit && [0,1].some(h => hit.position.equals(door.offset(0,h,0))) })
  if (!point) throw Error('door-blocked')
  await bot.lookAt(point,true)
  signal.throwIfAborted()
  await bot.activateBlock(read(bot,door))
  for (let tick=0;open(read(bot,door)) !== want;tick++) {
    if (tick > 20) throw Error('door-blocked')
    signal.throwIfAborted()
    await bot.waitForTicks(1)
  }
}

async function pass(bot, plan, signal) {
  const good = Array.isArray(plan?.door) && plan.door.length === 3 && plan.door.every(Number.isSafeInteger)
  if (!good) throw Error('invalid-command')
  const door = new Vec3(...plan.door), here = bot.entity.position.floored(), side = dirs.find(([x,z]) => door.offset(x,0,z).equals(here))
  if (!wooden(read(bot,door)) || !wooden(read(bot,door.offset(0,1,0)))) throw Error('door-changed')
  if (!side || !bot.entity.onGround || bot.currentWindow) throw Error('start-mismatch')
  const goal = door.offset(-side[0],0,-side[1])
  const fit = p => classify(read(bot,p.offset(0,-1,0)),'floor') === 'clear' && [0,1].every(h => classify(read(bot,p.offset(0,h,0)),'feet') !== 'blocked') &&
    !dirs.some(([x,z]) => [-1,0,1].some(h => is('hazard',read(bot,p.offset(x,h,z)))))
  if (!fit(goal) || classify(read(bot,door.offset(0,-1,0)),'floor') !== 'clear') throw Error('terrain-obstruction')
  const health = bot.health, before = open(read(bot,door))
  try {
    // First into the middle, so that he does not catch on the frame.
    for (const p of [here,door,goal]) {
      const middle = p.offset(.5,0,.5), off = () => Math.hypot(middle.x-bot.entity.position.x,middle.z-bot.entity.position.z)
      if (p === door) {
        bot.clearControlStates()
        await turn(bot,door,true,signal)
      }
      for (let tick=0;off() > .15;tick++) {
        signal.throwIfAborted()
        if (tick > 60) throw Error('stalled')
        if (bot.health < health) throw Error('health-dropped')
        const {x,z} = bot.entity.position
        await bot.look(Math.atan2(x-middle.x,z-middle.z),0,true)
        // He slides on for about 2.2 times what he covers in a tick, so he lets go in time instead of ducking. Only a small correction is made at a creep.
        const gone = Math.hypot(bot.entity.velocity.x,bot.entity.velocity.z), rest = off()
        bot.setControlState('sneak',rest < .3 && gone < .03)
        bot.setControlState('forward',rest > gone*2.2 || gone < .03)
        await bot.waitForTicks(1)
      }
    }
    bot.clearControlStates()
    await bot.waitForTicks(4)
    // Open doors let monsters in.
    if (!before) await turn(bot,door,false,signal)
  } finally { bot.clearControlStates() }
  return {side:[goal.x,goal.y,goal.z],closed:!open(read(bot,door))}
}
module.exports = {pass,wooden}
