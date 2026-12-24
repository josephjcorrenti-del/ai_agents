'use strict'
// Loose material in plain sight that can be dug without leaving a drop beside it.
const {classify} = require('./terrain.cjs')
const {gatherRule} = require('./knowledge.cjs')
const reach = 32
const sides = [[1,0],[-1,0],[0,1],[0,-1]]

function seek(bot, item) {
  if (gatherRule(item)?.rule !== 'raised') throw Error('invalid-command')
  const here = bot.entity.position.floored(), read = p => bot.blockAt(p,false), found = []
  const eye = bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0)
  const full = p => classify(read(p),'floor') === 'clear', open = p => classify(read(p),'feet') === 'clear'
  for (let x=-reach;x<=reach;x++) for (let z=-reach;z<=reach;z++) for (let y=-5;y<=4;y++) {
    const p = here.offset(x,y,z)
    if (read(p)?.name !== item || ![1,2,3].every(h => open(p.offset(0,h,0))) || !full(p.offset(0,-1,0)) ||
        !sides.every(([a,b]) => full(p.offset(a,0,b)))) continue
    // At least one side must be a place to stand.
    if (!sides.some(([a,b]) => open(p.offset(a,1,b)) && open(p.offset(a,2,b)))) continue
    found.push(p)
  }
  const seen = []
  for (const p of found.sort((a,b) => a.distanceTo(here)-b.distanceTo(here)).slice(0,400)) {
    const way = p.offset(.5,.99,.5).minus(eye)
    if (bot.world?.raycast(eye,way.normalize(),50)?.position?.equals(p)) seen.push([p.x,p.y,p.z])
    if (seen.length >= 12) break
  }
  return seen
}
module.exports = {seek}
