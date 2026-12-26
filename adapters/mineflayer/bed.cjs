'use strict'
// Put the carried bed down, sleep in it and take it back. Whether it is time for that is decided by the planner.
const {Vec3} = require('vec3')
const {storm} = require('./shelter.cjs')
const {navigate} = require('./navigate.cjs')
const bedtime = 12542 // When the game lets anyone lie down.
const doze = 600 // Ticks in bed, so that others can lie down too. The game skips the night 100 ticks after the last one did.
const read = (bot,p) => bot.blockAt(p,false)
const carried = bot => bot.inventory.items().find(i => i.name.endsWith('_bed'))
const cube = b => b?.boundingBox === 'block' && b.shapes?.some(s => s.join() === '0,0,0,1,1,1')

// Two free places in a row in front of him, on solid ground.
function site(bot) {
  const here = bot.entity.position.floored()
  const free = p => read(bot,p)?.name === 'air' && read(bot,p.offset(0,1,0))?.name === 'air' && cube(read(bot,p.offset(0,-1,0))) &&
    !Object.values(bot.entities ?? {}).some(e => e !== bot.entity && e.position && e.position.distanceTo(p.offset(.5,.3,.5)) < 1.2)
  const way = [[1,0],[0,1],[-1,0],[0,-1]].find(([x,z]) => free(here.offset(x,0,z)) && free(here.offset(2*x,0,2*z)))
  return way ? {foot:here.offset(way[0],0,way[1]),head:here.offset(2*way[0],0,2*way[1])} : null
}

async function pack(bot, {foot,head}, name, signal) {
  const mine = () => read(bot,foot)?.name === name || read(bot,head)?.name === name
  for (let turn=0;turn<3 && mine();turn++) {
    const part = [foot,head].find(p => read(bot,p)?.name === name)
    await bot.lookAt(part.offset(.5,.5,.5),true)
    try { await bot.dig(read(bot,part),true) } catch { await bot.waitForTicks(10) }
    signal.throwIfAborted()
  }
  for (let tick=0;tick<30 && !carried(bot);tick++) await bot.waitForTicks(1)
  if (carried(bot) || mine()) return
  // It fell at the head end, out of reach. Step over there.
  const from = bot.entity.position.floored(), path = [[from.x,from.z]]
  for (let [x,z] = path[0]; x !== head.x || z !== head.z;) {
    if (x !== head.x) x += Math.sign(head.x-x); else z += Math.sign(head.z-z)
    path.push([x,z])
  }
  if (path.length > 1 && path.length < 6 && from.y === head.y) await navigate(bot,{path,y:from.y},signal)
  for (let tick=0;tick<30 && !carried(bot);tick++) await bot.waitForTicks(1)
}

async function rest(bot, signal, halted=() => false) {
  const bed = carried(bot), place = bed && site(bot)
  if (!place || bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' || !bot.entity.onGround || bot.currentWindow) throw Error('shelter-blocked')
  for (let tick=0;tick<600 && !storm(bot) && bot.time.timeOfDay < bedtime;tick++) {
    if (halted()) return {slept:false,packed:true}
    signal.throwIfAborted()
    await bot.waitForTicks(1)
  }
  const {name} = bed
  await bot.equip(bed,'hand')
  await bot.look(Math.atan2(bot.entity.position.x-place.head.x-.5,bot.entity.position.z-place.head.z-.5),0,true) // It points the way he looks.
  try { await bot.placeBlock(read(bot,place.foot.offset(0,-1,0)),new Vec3(0,1,0)) } catch { /* Judged by the block below. */ }
  if (read(bot,place.foot)?.name !== name) throw Error('shelter-blocked')
  // The server sends the head end after the foot. Until then it is only half a bed.
  for (let tick=0;tick<40 && read(bot,place.head)?.name !== name;tick++) await bot.waitForTicks(1)
  let slept = false, why
  try {
    await bot.sleep(read(bot,place.foot))
    slept = true
    // Others who are awake keep the night going. Then lying here longer only makes him easy prey.
    for (let tick=0;tick<doze && bot.isSleeping && !halted();tick++) { signal.throwIfAborted(); await bot.waitForTicks(1) }
  } catch (error) {
    signal.throwIfAborted()
    why = String(error.message).slice(0,80) // Monsters nearby, or refused by the server.
  }
  if (bot.isSleeping) await bot.wake()
  for (let tick=0;tick<60 && (bot.isSleeping || tick < 15 || !bot.entity.onGround);tick++) await bot.waitForTicks(1)
  if (!halted()) await pack(bot,place,name,signal)
  return {slept,...(why ? {why} : {}),packed:!!carried(bot),at:[place.foot.x,place.foot.y,place.foot.z]}
}
module.exports = {rest, site}
