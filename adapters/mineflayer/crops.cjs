'use strict'
// See which plants of a farm are ripe, cut those and plant again. Which field to work on, and from where, is decided by the planner.
const {Vec3} = require('vec3')
const {is, current} = require('./knowledge.cjs')
const reach = 32 // How far a field is looked at.
const arm = 4
const eye = bot => bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0)
const crop = name => { const all = current().crops; if (!Object.hasOwn(all,name)) throw Error('invalid-command'); return all[name] }
const array = p => [p.x,p.y,p.z]
const held = (bot,name) => bot.inventory.items().filter(i => i.name === name).reduce((n,i) => n+i.count,0)

// Plants have no body, so only walls and ground hide what is behind them.
function visible(bot, p) {
  const from = eye(bot), way = p.offset(.5,.3,.5).minus(from), far = way.norm()
  const hit = far < .1 ? null : bot.world?.raycast(from,way.normalize(),far)
  return !hit || !!hit.position?.equals(p) // Fruit has a body of its own.
}

const sides = [[1,0,'west'],[-1,0,'east'],[0,1,'north'],[0,-1,'south']]
const stems = () => Object.values(current().crops).flatMap(rule => rule.stem ? [rule.stem,rule.attached] : [])

// Beside a stem the ground stays free for its fruit.
const kept = (bot, p) => sides.some(([dx,dz]) => stems().includes(bot.blockAt(p.offset(dx,0,dz),false)?.name))
// A stem needs a free place beside it, or it never bears.
const room = (bot, rule, p) => sides.some(([dx,dz]) => {
  const ground = bot.blockAt(p.offset(dx,-1,dz),false)
  return is('open',bot.blockAt(p.offset(dx,0,dz),false)) && (ground?.name === rule.soil || is('stump_soil',ground) && !is('gravity',ground))
})

// What can be done at one place: 'ripe' to be cut, 'bare' to be planted, 'growing' to be left alone, or null.
function state(bot, rule, p) {
  const read = dy => bot.blockAt(p.offset(0,dy,0),false), here = read(0)
  if (rule.keep) {
    // A stalk that grows up again from what is left standing.
    if (here?.name !== rule.block) return null
    let below = 0
    while (below <= rule.keep && read(-below-1)?.name === rule.block) below++
    return below === rule.keep ? 'ripe' : below === 0 && read(rule.keep)?.name !== rule.block ? 'growing' : null
  }
  // Only fruit still on its stem. One that was put somewhere belongs to someone.
  if (rule.stem && here?.name === rule.block) return sides.some(([dx,dz,facing]) => {
    const stem = bot.blockAt(p.offset(dx,0,dz),false)
    return stem?.name === rule.attached && stem.getProperties().facing === facing
  }) ? 'ripe' : null
  if (read(-1)?.name !== rule.soil) return null
  if (rule.stem && here?.name === rule.stem) return 'growing'
  if (here?.name === rule.block) return Number(here.getProperties?.().age) >= rule.ripe ? 'ripe' : 'growing'
  return is('open',here) && !kept(bot,p) ? 'bare' : null
}

// Every known crop in sight, with what lies on the ground from it.
function fields(bot) {
  const here = bot.entity.position.floored(), all = Object.entries(current().crops), found = {}, bare = {}
  for (let x=-reach;x<=reach;x++) for (let z=-reach;z<=reach;z++) for (let y=-6;y<=6;y++) {
    const p = here.offset(x,y,z), name = bot.blockAt(p,false)?.name
    if (!name) continue
    for (const [item,rule] of all) {
      // A bare place shows by its soil, one block further down.
      const at = name === rule.block || name === rule.stem ? p : name === rule.soil ? p.offset(0,1,0) : null
      if (!at || name === rule.soil && !is('open',bot.blockAt(at,false))) continue
      const what = state(bot,rule,at)
      if (!what || !visible(bot,at)) continue
      // Whose turn it is on a bare place is for the planner to say.
      const list = what === 'bare' ? bare[rule.soil] ??= [] : (found[item] ??= {ripe:[],growing:[]})[what]
      if (list.length < 256) list.push(array(at))
      if (what === 'bare') break
    }
  }
  return {fields:found,bare,drops:fallen(bot,new Set(all.flatMap(([item,rule]) => [item,rule.seed])))}
}

// What lies on the ground nearby, of the wanted kinds.
function fallen(bot, wanted) {
  const drops = []
  for (const entity of Object.values(bot.entities ?? {})) {
    let stack
    try { stack = entity.getDroppedItem?.() } catch { continue }
    if (!stack || !wanted.has(stack.name) || entity.position.distanceTo(bot.entity.position) > 16) continue
    drops.push({name:stack.name,position:array(entity.position).map(n => Math.round(n*100)/100)})
  }
  return drops.slice(0,64)
}

// From where he stands, cut what is ripe and plant what is bare. Anything else among the targets is left alone.
async function tend(bot, {crop:item,targets}, signal, halted=() => false) {
  const rule = crop(item), health = bot.health
  if (!Array.isArray(targets) || !targets.length || targets.length > 32 ||
      !targets.every(p => Array.isArray(p) && p.length === 3 && p.every(Number.isSafeInteger))) throw Error('invalid-command')
  if (bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' || !bot.entity.onGround || bot.currentWindow) throw Error('harvest-precondition')
  const places = targets.map(p => new Vec3(...p)), result = {cut:0,planted:0}
  const near = p => p.offset(.5,.3,.5).distanceTo(eye(bot)) <= arm && visible(bot,p)
  const go = () => {
    signal.throwIfAborted()
    if (bot.health < health) throw Error('health-dropped')
    return !halted()
  }
  for (const p of places) {
    if (!go()) break
    if (state(bot,rule,p) !== 'ripe' || !near(p)) continue
    await bot.lookAt(p.offset(.5,.3,.5),true)
    await bot.dig(bot.blockAt(p,false),'ignore')
    if (bot.blockAt(p,false)?.name !== rule.block) result.cut++
  }
  // What falls can be picked up after half a second. It may hold the seed for the next plant.
  if (result.cut) await bot.waitForTicks(16)
  for (const p of rule.seed ? places : []) {
    if (!go()) break
    if (state(bot,rule,p) !== 'bare' || !near(p) || rule.stem && !room(bot,rule,p)) continue
    const seed = bot.inventory.items().find(i => i.name === rule.seed)
    if (!seed) break
    if (bot.heldItem?.name !== rule.seed) await bot.equip(seed,'hand')
    try { await bot.placeBlock(bot.blockAt(p.offset(0,-1,0),false),new Vec3(0,1,0)) } catch { continue } // Refused by the server. Counted below.
    if (bot.blockAt(p,false)?.name === (rule.stem ?? rule.block)) result.planted++
  }
  await bot._syncWindow?.(bot.inventory)
  signal.throwIfAborted()
  return {...result,seeds:rule.seed ? held(bot,rule.seed) : 0}
}
module.exports = {fields, tend, state, kept, visible, fallen, eye, arm}
