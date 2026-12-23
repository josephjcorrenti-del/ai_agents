'use strict'
const {classify} = require('./terrain.cjs')
const {gatheredBy} = require('./knowledge.cjs')
const sides = [[0,-1],[1,0],[0,1],[-1,0]]

function safeGround(bot, target, removed = false, p = bot.entity.position, source = null) {
  const base = p.floored()
  const dx = target.x - base.x
  const dz = target.z - base.z
  if (!bot.entity.onGround || p.y !== target.y + 1 ||
      !sides.some(([x,z]) => x === dx && z === dz)) return false
  // Straddling the target edge is OK. Keep the center on retained
  // support and avoid touching a third column or the opposite edge.
  const x = p.x - base.x - .5
  const z = p.z - base.z - .5
  const along = x*dx + z*dz
  if (Math.abs(x*dz - z*dx) > .15 || along < -.15) return false
  // Avoid the braking margin where the route checker sees a gap but
  // the actual player footprint does not qualify for an edge retreat.
  if (along >= .16 && along <= .20) return false
  const read = pos => bot.blockAt(pos, false)
  const full = pos => classify(read(pos), 'floor') === 'clear'
  const open = pos => classify(read(pos), 'feet') === 'clear'
  const block = read(target)
  if (removed ? block?.name !== 'air' :
    !(source ? [source] : gatheredBy('raised')).includes(block?.name) || !full(target)) return false
  if (!full(target.offset(0,-1,0)) ||
      !sides.every(([a,b]) => full(target.offset(a,0,b)))) return false
  // Require headroom over the cut, the standing block and a level exit.
  for (const step of [1,0,-1]) {
    const cell = base.offset(step*dx,0,step*dz)
    if (!open(cell) || !open(cell.offset(0,1,0))) return false
    if (step >= 0 && !open(cell.offset(0,2,0))) return false
    if (step !== 1 && (!full(cell.offset(0,-1,0)) || !full(cell.offset(0,-2,0)))) return false
  }
  return true
}

function groundOptions(bot) {
  const p = bot.entity.position
  return sides.map(([x,z]) => p.floored().offset(x,-1,z))
    .filter(t => safeGround(bot,t))
    .sort((a,b) => p.distanceTo(a.offset(.5,1,.5)) - p.distanceTo(b.offset(.5,1,.5)))
    .map(t => ({name: bot.blockAt(t,false).name, position:[t.x,t.y,t.z]}))
}
module.exports = {safeGround, groundOptions}
