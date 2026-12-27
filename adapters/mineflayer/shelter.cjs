'use strict'
// Spend the night in a sealed hole three blocks deep, and cut steps back out of it.
const {classify} = require('./terrain.cjs')
const {is} = require('./knowledge.cjs')
const {elevation} = require('./elevation.cjs')
const {tools} = require('./mining.cjs')
const depth = 3
const highest = 8 // Most steps dug to get out.
const axes = {north:[0,-1],east:[1,0],south:[0,1],west:[-1,0]}
const sides = Object.values(axes)
const read = (bot,p) => bot.blockAt(p,false)
const solid = (bot,p) => read(bot,p)?.boundingBox === 'block'
const stable = (bot,p) => is('excavation_stable',read(bot,p))
const open = b => is('open',b) || classify(b,'feet') === 'trial'
const dusk = 11500
// A thunderstorm darkens the sky as far as monsters need, at any hour.
const storm = bot => bot.isRaining === true && bot.thunderState > .9
const evening = bot => (bot.time?.timeOfDay ?? 0) >= dusk || storm(bot)

// Solid on every side, above and below. Nothing can walk in.
function sealed(bot) {
  const base = bot.entity.position.floored()
  return [base.offset(0,-1,0),base.offset(0,2,0),...[0,1].flatMap(y => sides.map(([x,z]) => base.offset(x,y,z)))].every(p => solid(bot,p))
}
// Undisturbed stable ground around and below the whole hole.
function diggable(bot, base) {
  const usable = p => stable(bot,p) && (!is('needs_pickaxe',read(bot,p)) || tools(bot).some(t => t.remaining > 6))
  for (let d=1;d<=depth;d++) {
    const p = base.offset(0,-d,0)
    if (!usable(p) || !sides.every(([x,z]) => stable(bot,p.offset(x,0,z)))) return false
  }
  return classify(read(bot,base.offset(0,-depth-1,0)),'floor') === 'clear' &&
    [0,1].every(y => open(read(bot,base.offset(0,y,0))))
}
// Level blocks nearby where a hole could be dug.
function spots(bot) {
  const here = bot.entity.position.floored(), found = []
  for (let x=-5;x<=5;x++) for (let z=-5;z<=5;z++) if (diggable(bot,here.offset(x,0,z))) found.push([here.x+x,here.z+z])
  return found
}

// Try several points. A ray along an exact grid line can miss the block it aims at.
async function dig(bot, p, points, signal) {
  const block = read(bot,p)
  if (open(block)) return
  if (is('needs_pickaxe',block)) {
    const tool = tools(bot).find(t => t.remaining > 1)
    if (!tool) throw Error('shelter-blocked')
    await bot.equip(bot.inventory.slots[tool.slot],'hand')
  }
  let seen = false
  for (const point of points) {
    await bot.lookAt(point,true)
    signal.throwIfAborted()
    if (seen = !!bot.blockAtCursor(4)?.position.equals(p)) break
  }
  if (!seen || !stable(bot,p) || !bot.canDigBlock(read(bot,p))) throw Error('shelter-blocked')
  await bot.dig(read(bot,p),true)
  if (!open(read(bot,p))) throw Error('shelter-blocked')
}
async function land(bot, y, signal) {
  for (let tick=0;tick<40;tick++) {
    if (bot.entity.onGround && bot.entity.position.y === y) return
    await bot.waitForTicks(1)
    signal.throwIfAborted()
  }
  throw Error('shelter-blocked')
}

async function burrow(bot, signal) {
  const base = bot.entity.position.floored(), at = bot.entity.position
  if (bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' || !bot.entity.onGround || at.y !== base.y ||
      Math.max(Math.abs(at.x-base.x-.5),Math.abs(at.z-base.z-.5)) > .15 || bot.currentWindow || !diggable(bot,base)) throw Error('shelter-blocked')
  for (let d=1;d<=depth;d++) {
    // Look again before every block. The next one down must still rest on something.
    if (!stable(bot,base.offset(0,-d,0)) || !solid(bot,base.offset(0,-d-1,0))) throw Error('shelter-blocked')
    await dig(bot,base.offset(0,-d,0),[.5,.4,.6].map(n => base.offset(n,1-d-.01,.5)),signal)
    await land(bot,base.y-d,signal)
  }
  await bot.waitForTicks(10)
  const roof = base.offset(0,-1,0)
  const cover = bot.inventory.items().find(i => is('excavation_stable',i))
  if (!cover) throw Error('shelter-blocked')
  await bot.equip(cover,'hand')
  for (const [x,z] of sides) {
    const wall = roof.offset(x,0,z)
    if (!solid(bot,wall) || solid(bot,roof)) continue
    const face = roof.minus(wall)
    await bot.lookAt(wall.offset(.5+face.x*.5,.3,.5+face.z*.5),true)
    signal.throwIfAborted()
    try { await bot.placeBlock(read(bot,wall),face) } catch { /* Try the next wall. */ }
  }
  if (!sealed(bot)) throw Error('shelter-blocked')
  return depth
}

// The steps out of a hole: remove the roof, then climb one block per step in one direction.
async function emerge(bot, signal) {
  const start = bot.entity.position.floored()
  // In the dug steps only the way back is open.
  const outside = p => sides.filter(([x,z]) => open(read(bot,p.offset(x,0,z))) && open(read(bot,p.offset(x,1,z)))).length >= 2
  if (outside(start)) return 0
  const dry = p => open(read(bot,p)) || stable(bot,p)
  const cuts = (p,[x,z]) => [p.offset(0,2,0),p.offset(x,2,z),p.offset(x,1,z)]
  const safe = (p,way) => classify(read(bot,p.offset(way[0],0,way[1])),'floor') === 'clear' &&
    cuts(p,way).every(q => dry(q) && !is('gravity',read(bot,q.offset(0,1,0))) &&
      [...sides.map(([x,z]) => q.offset(x,0,z)),q.offset(0,1,0)].every(dry))
  // Uphill the surface keeps rising, so take the direction that reaches it soonest.
  const length = way => {
    let p = start
    for (let n=1;n<=highest && safe(p,way);n++) {
      p = p.offset(way[0],1,way[1])
      if (outside(p)) return n
    }
    return Infinity
  }
  const name = Object.keys(axes).sort((a,b) => length(axes[a])-length(axes[b]))[0]
  if (length(axes[name]) === Infinity) throw Error('shelter-blocked')
  let climbed = 0
  for (;climbed<highest;climbed++) {
    const p = bot.entity.position.floored()
    if (climbed && outside(p)) break
    if (!safe(p,axes[name])) throw Error('shelter-blocked')
    for (const q of cuts(p,axes[name])) {
      if (open(read(bot,q))) continue
      const dx = p.x-q.x, dz = p.z-q.z
      const points = !dx && !dz ? [.5,.4,.6].map(n => q.offset(n,.01,.5)) : [.5,.1,.9].flatMap(h => [.5,.35,.65].map(t =>
        q.offset(dx ? (dx>0?.99:.01) : t,h,dz ? (dz>0?.99:.01) : t)))
      await dig(bot,q,points,signal)
    }
    await bot.waitForTicks(10)
    await elevation(bot,'up',name,signal,true)
  }
  if (!outside(bot.entity.position.floored())) throw Error('shelter-blocked')
  return climbed
}
module.exports = {dig, sealed, spots, burrow, emerge, evening, storm}
