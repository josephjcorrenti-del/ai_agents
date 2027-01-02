'use strict'
// Notice hostile mobs and hit back when told to. Distances and choices come from the planner.
const {current} = require('./knowledge.cjs')
const {sealed, storm} = require('./shelter.cjs')
const own = (o,k) => Object.hasOwn(o,k)
const middle = e => e.position.offset(0,(e.height ?? 1.8)/2,0)
const eye = bot => bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0)
// From the eyes to the nearest point of a mob, which is how the game measures reach.
function reach(bot, e) {
  const from = eye(bot), half = (e.width || .6)/2, p = e.position, near = (v,a,b) => Math.max(a-v,0,v-b)
  return Math.hypot(near(from.x,p.x-half,p.x+half),near(from.y,p.y,p.y+(e.height ?? 1.8)),near(from.z,p.z-half,p.z+half))
}
const memory = 30000 // How long an injury counts as recent.
const critical = 4 // Two hearts.

function sees(bot, entity) {
  const from = eye(bot), way = middle(entity).minus(from), far = way.norm()
  // Something this close on the same level is heard, even behind a tree.
  if (far <= 6 && Math.abs(entity.position.y-bot.entity.position.y) < 2) return true
  return !bot.world?.raycast(from,way.normalize(),far)
}

// Under rock it is always dark, so what is calm by day is not calm there.
function roofed(bot, p) {
  for (let y=2;y<=24;y++) {
    const b = bot.blockAt?.(p.offset(0,y,0),false)
    if (b?.boundingBox === 'block' && !/_leaves$|_log$/.test(b.name)) return true
  }
  return false
}

function watch(bot, wary, alarm, dying) {
  const {mobs} = current()
  if (wary === null || typeof wary !== 'object' || !Object.entries(wary).every(([name,far]) =>
    own(mobs,name) && Number.isInteger(far) && far >= 1 && far <= 24)) throw Error('invalid-command')
  let health = bot.health, hurt = -Infinity, ticks = 0
  const injured = () => Date.now()-hurt < memory
  // With `far`, everything hostile he sees up to there, and not only what is close enough to act on.
  function nearby(margin=0, far=0) {
    if (sealed(bot)) return [] // Nothing outside matters behind solid walls.
    const here = bot.entity?.position, found = []
    if (!here) return found
    for (const e of Object.values(bot.entities ?? {})) {
      if (e === bot.entity || !e.position || !own(wary,e.name)) continue
      const distance = e.position.distanceTo(here), {calm} = mobs[e.name]
      if (distance > (far || wary[e.name]+margin)) continue
      if ((calm === 'always' || calm === 'gold' && (bot.inventory?.slots ?? []).slice(5,9).some(i => /^golden_/.test(i?.name ?? '')) || calm === 'day' && bot.time?.isDay === true && !storm(bot) && !roofed(bot,e.position)) && !injured()) continue
      if (!sees(bot,e)) continue
      found.push({name:e.name,position:[e.position.x,e.position.y,e.position.z].map(n => Math.round(n*10)/10),
        distance:Math.round(distance*10)/10})
    }
    return found.sort((a,b) => a.distance-b.distance).slice(0,8)
  }
  bot.on('health',() => {
    const dropped = bot.health < health
    health = bot.health
    if (!dropped) return
    hurt = Date.now()
    // Leave at once when nearly dead. There may be no time to ask the planner.
    if (health > 0 && health <= critical) dying()
  })
  bot.on('physicsTick',() => { if (++ticks%5 === 0 && nearby().length) alarm() })
  // Whether something that explodes stands right outside, also behind the walls of his shelter.
  const lurking = () => Object.values(bot.entities ?? {}).some(e => e !== bot.entity && e.position && own(mobs,e.name) && mobs[e.name].explodes &&
    Math.hypot(e.position.x-bot.entity.position.x,e.position.z-bot.entity.position.z) < 7 && Math.abs(e.position.y-bot.entity.position.y) < 4)
  return {nearby, lurking, threatened: () => injured() || nearby(8).length > 0}
}

// Stand and hit the nearest listed mob until none has been in reach for `patience` ticks. Never chases.
// With `cornered`, a creeper may be hit once, which throws it back far enough to run.
// With `alone`, a second mob close by ends it, and a creeper from further away.
async function fight(bot, {foes,weapon,retreat,patience=20,alone=false,cornered=false}, signal) {
  const {mobs,weapons} = current()
  if (!Array.isArray(foes) || !foes.every(n => own(mobs,n) && (cornered || !mobs[n].explodes)) || !Number.isFinite(retreat) ||
      !Number.isInteger(patience) || patience < 20 || patience > 100 || typeof alone !== 'boolean' || typeof cornered !== 'boolean' ||
      weapon !== null && !own(weapons,weapon)) throw Error('invalid-command')
  const tool = weapon && bot.inventory.items().find(i => i.name === weapon)
  if (tool) await bot.equip(tool,'hand')
  const pause = Math.max(10,tool ? weapons[weapon].cooldown : 5) // A mob ignores hits for half a second after one.
  // Thrown back is not gone: on stairs it takes a while to return.
  const coming = () => alone && Object.values(bot.entities).some(e => e !== bot.entity && foes.includes(e.name) && e.position?.distanceTo(bot.entity.position) < 6)
  let hits = 0, ready = 0, quiet = 0
  for (let tick=0;tick<200 && quiet<(hits && !coming() ? 20 : patience);tick++) {
    signal.throwIfAborted()
    if (bot.health <= retreat) break
    // Standing still beside something about to explode is worse than being hit.
    if ((!cornered || hits) && Object.values(bot.entities).some(e => own(mobs,e.name) && mobs[e.name].explodes && e.position?.distanceTo(bot.entity.position) < 5)) break
    if (alone && Object.values(bot.entities).filter(e => e !== bot.entity && own(mobs,e.name) && mobs[e.name].calm !== 'always' &&
      e.position?.distanceTo(bot.entity.position) < (mobs[e.name].explodes ? 12 : 8)).some((e,i) => i > 0 || mobs[e.name].explodes)) break
    const target = Object.values(bot.entities).filter(e => e !== bot.entity && foes.includes(e.name) && e.position &&
      reach(bot,e) <= 2.9).sort((a,b) => a.position.distanceTo(bot.entity.position)-b.position.distanceTo(bot.entity.position))[0]
    if (target) {
      quiet = 0
      await bot.lookAt(middle(target),true)
      if (tick >= ready) { bot.attack(target); hits++; ready = tick+pause }
    } else quiet++
    await bot.waitForTicks(1)
  }
  return {hits}
}
module.exports = {watch, fight}
