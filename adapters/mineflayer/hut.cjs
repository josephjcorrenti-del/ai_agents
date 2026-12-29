'use strict'
// Spend the night above ground, closed in by blocks he puts around himself. In the morning he takes them back.
const {Vec3} = require('vec3')
const {classify} = require('./terrain.cjs')
const {is} = require('./knowledge.cjs')
const {tools} = require('./mining.cjs')
const {sealed} = require('./shelter.cjs')
const {center} = require('./navigate.cjs')
const {settle} = require('./bag.cjs')
const sides = [[1,0],[-1,0],[0,1],[0,-1]]
const read = (bot,p) => bot.blockAt(p,false)
const solid = (bot,p) => read(bot,p)?.boundingBox === 'block'
const whole = (bot,p) => classify(read(bot,p),'floor') === 'clear'
const vacant = b => is('open',b) || is('undergrowth',b)
const ready = bot => bot.game.dimension === 'overworld' && bot.game.gameMode === 'survival' && bot.entity.onGround && !bot.currentWindow

// Loose blocks he carries. Stone only when he has a pickaxe to take it back with.
function material(bot) {
  const hard = i => !['dirt'].includes(i.name)
  const pick = tools(bot).some(t => t.name.endsWith('_pickaxe') && t.remaining > 10)
  return bot.inventory.items().filter(i => is('rubble',i) && !is('falls',i) && (pick || !hard(i))).sort((a,b) => hard(a)-hard(b) || b.count-a.count)
}

// What has to be placed around someone who stands here, in this order: [place, the block it is put against]. Null when it cannot be done.
function plan(bot, base) {
  const wanted = [], stands = p => solid(bot,p) || wanted.some(([q]) => q.equals(p))
  if (!whole(bot,base.offset(0,-1,0)) || ![0,1].every(h => vacant(read(bot,base.offset(0,h,0))))) return null
  for (const h of [0,1]) for (const [x,z] of sides) {
    const p = base.offset(x,h,z)
    if (whole(bot,p)) continue
    // A torch, a crop, a door or a chest is not in the way of anything. It stays.
    if (!vacant(read(bot,p)) || !(h ? stands(p.offset(0,-1,0)) : whole(bot,p.offset(0,-1,0)))) return null
    wanted.push([p,p.offset(0,-1,0)])
  }
  const roof = base.offset(0,2,0)
  if (whole(bot,roof)) return wanted
  if (!vacant(read(bot,roof))) return null
  // The roof needs something beside it to hold on to.
  let beside = sides.map(([x,z]) => roof.offset(x,0,z)).find(p => whole(bot,p))
  if (!beside) {
    beside = sides.map(([x,z]) => roof.offset(x,0,z)).find(p => vacant(read(bot,p)))
    if (!beside) return null
    wanted.push([beside,beside.offset(0,-1,0)])
  }
  wanted.push([roof,beside])
  return wanted
}

// Level places nearby where he has enough blocks for it.
function huts(bot) {
  const here = bot.entity.position.floored(), found = [], enough = material(bot).reduce((n,i) => n+i.count,0)
  for (let x=-5;x<=5;x++) for (let z=-5;z<=5;z++) {
    const p = here.offset(x,0,z), wanted = enough && plan(bot,p)
    if (wanted && wanted.length <= enough) found.push([p.x,p.z])
  }
  return found
}

// `shell` fills with what stands, also when he is cut short.
async function shut(bot, signal, shell=[]) {
  const base = bot.entity.position.floored(), at = bot.entity.position, wanted = ready(bot) && plan(bot,base)
  if (!wanted || at.y !== base.y || Math.max(Math.abs(at.x-base.x-.5),Math.abs(at.z-base.z-.5)) > .15) throw Error('shelter-blocked')
  for (const [p,against] of wanted) {
    for (let tries=0;tries<3 && !solid(bot,p);tries++) {
      signal.throwIfAborted()
      const item = material(bot)[0], face = p.minus(against)
      if (!item) throw Error('shelter-blocked')
      if (is('undergrowth',read(bot,p))) { await bot.lookAt(p.offset(.5,.3,.5),true); try { await bot.dig(read(bot,p),true) } catch { /* Judged by the block below. */ } }
      if (bot.heldItem?.slot !== item.slot) try { await bot.equip(item,'hand') } catch { throw Error('shelter-blocked') } // What stands already is taken back.
      await bot.lookAt(against.offset(.5,.5,.5).plus(face.scaled(.5)),true)
      try { await bot.placeBlock(read(bot,against),face) } catch { await bot.waitForTicks(5) }
      await settle(bot)
      if (solid(bot,p)) shell.push([p.x,p.y,p.z])
    }
    if (!solid(bot,p)) throw Error('shelter-blocked')
  }
  if (!sealed(bot)) throw Error('shelter-blocked')
  return shell
}

// Take back what he placed, from the top. Returns what still stands. Anything he did not place stays.
async function open(bot, shell, signal, danger=() => false) {
  const base = bot.entity.position.floored()
  const near = ([x,y,z]) => Math.abs(x-base.x)+Math.abs(z-base.z) <= 1 && y >= base.y && y <= base.y+2
  if (!Array.isArray(shell) || shell.length > 12 || !shell.every(p => Array.isArray(p) && p.length === 3 && p.every(Number.isSafeInteger))) throw Error('invalid-command')
  const left = []
  for (const at of [...shell].sort((a,b) => b[1]-a[1] || (Math.abs(a[0]-base.x)+Math.abs(a[2]-base.z))-(Math.abs(b[0]-base.x)+Math.abs(b[2]-base.z)))) {
    const p = new Vec3(...at), b = read(bot,p)
    if (!is('rubble',b)) continue // It is gone, or something else stands there now.
    if (!near(at)) { left.push(at); continue }
    signal.throwIfAborted()
    const pick = !b.canHarvest(null) && tools(bot).find(t => t.name.endsWith('_pickaxe') && b.canHarvest(bot.inventory.slots[t.slot].type))
    if (pick) await bot.equip(bot.inventory.slots[pick.slot],'hand')
    const dx = base.x-p.x, dz = base.z-p.z
    const points = !dx && !dz ? [.5,.4,.6].map(n => p.offset(n,.01,.5)) : [.5,.1,.9].flatMap(h => [.5,.35,.65].map(t => p.offset(dx ? (dx>0?.99:.01) : t,h,dz ? (dz>0?.99:.01) : t)))
    for (const point of points) { await bot.lookAt(point,true); if (bot.blockAtCursor(4)?.position.equals(p)) break }
    for (let tries=0;tries<3 && solid(bot,p) && bot.blockAtCursor(4)?.position.equals(p);tries++) {
      signal.throwIfAborted()
      try { await bot.dig(read(bot,p),true) } catch { await bot.waitForTicks(5) }
    }
    if (solid(bot,p)) left.push(at)
  }
  await bot.waitForTicks(20) // Most pieces come to him by themselves.
  if (!inside(bot) && !danger()) {
    await gather(bot,signal,danger)
    await center(bot,signal)
  }
  return left
}

// Step towards the pieces that fell just out of reach, as long as the ground between is level and free.
async function gather(bot, signal, danger) {
  const given = new Set()
  for (let n=0;n<8;n++) {
    const at = bot.entity.position, here = at.floored()
    const next = Object.values(bot.entities ?? {}).filter(e => {
      let name
      try { name = e.getDroppedItem?.()?.name } catch { return false }
      return is('rubble',{name}) && !given.has(e.id) && Math.abs(e.position.y-at.y) < 1 && Math.hypot(e.position.x-at.x,e.position.z-at.z) < 5
    }).sort((a,b) => a.position.distanceTo(at)-b.position.distanceTo(at))[0]
    if (!next || danger()) return
    given.add(next.id)
    const to = next.position.clone(), cell = to.floored()
    const cells = []
    for (let x=Math.min(here.x,cell.x);x<=Math.max(here.x,cell.x);x++) for (let z=Math.min(here.z,cell.z);z<=Math.max(here.z,cell.z);z++) cells.push(new Vec3(x,here.y,z))
    if (!cells.every(p => whole(bot,p.offset(0,-1,0)) && vacant(read(bot,p)) && vacant(read(bot,p.offset(0,1,0))))) continue
    await bot.lookAt(new Vec3(to.x,at.y+(bot.entity.eyeHeight || 1.62),to.z),true)
    bot.setControlState('forward',true)
    try {
      for (let tick=0;tick<20 && bot.entities[next.id] && Math.hypot(to.x-bot.entity.position.x,to.z-bot.entity.position.z) > .4;tick++) {
        await bot.waitForTicks(1)
        signal.throwIfAborted()
      }
    } finally { bot.clearControlStates() }
    await bot.waitForTicks(6)
    signal.throwIfAborted()
  }
}
const inside = (bot, base=bot.entity.position.floored()) => !sides.some(([x,z]) => [0,1].every(h => classify(read(bot,base.offset(x,h,z)),'feet') !== 'blocked'))
module.exports = {huts, shut, open, inside}
