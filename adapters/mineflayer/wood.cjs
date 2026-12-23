'use strict'
const {classify} = require('./terrain.cjs')
const logs = new Set(Object.keys(require('../../src/minecraft_knowledge/data/java-1.21.1.json').plank_recipes).filter(n=>n.endsWith('_log')))
const treeLog = name => logs.has(name)
const dry = b => b?.name?.endsWith('_leaves') && String(b.getProperties?.().waterlogged)==='false'

// Only a clear drop directly onto solid footing, with natural foliage nearby.
function pickupColumn(bot,p,name) {
  const base = bot.entity.position.floored()
  const height = p.y-base.y
  const read = q => bot.blockAt(q,false)
  if (!treeLog(name) || height < 3 || height > 5 || read(p)?.name !== name ||
      classify(read(p.offset(0,-height-1,0)),'floor') !== 'clear') return false
  for (let i=1;i<=height;i++) if (read(p.offset(0,-i,0))?.name !== 'air') return false
  const sides = [[1,0],[-1,0],[0,1],[0,-1]].map(([x,z])=>read(p.offset(x,0,z)))
  const above = read(p.offset(0,1,0))
  if (![above,...sides].some(dry) || ![above,...sides].every(b=>dry(b)||b?.name==='air'||b?.name===name)) return false
  return true
}
function overhead(bot,p,name) {
  if (!pickupColumn(bot,p,name)) return false
  const eye = bot.entity.position.offset(0,bot.entity.eyeHeight||1.62,0)
  const ray = p.offset(.51,.05,.5).minus(eye)
  const range = ray.norm()+.2  // normalize mutates the vector.
  return !!bot.world?.raycast(eye,ray.normalize(),range)?.position.equals(p)
}
// Apply the same neighbor restrictions during ranking as at dig time.
function obstructed(bot,base,name,gap) {
  const target = base.offset(0,gap ? 2 : 1,0)
  const read = q => bot.blockAt(q,false)
  const vertical = b => b?.name === name && b.getProperties?.().axis === 'y'
  const above = read(target.offset(0,1,0))
  if (!vertical(read(base)) || !vertical(read(target)) || !(vertical(above) || (gap && dry(above)))) return true
  return [[1,0],[-1,0],[0,1],[0,-1]].some(([x,z])=>{
    const b=read(target.offset(x,0,z))
    return classify(b,'feet') !== 'clear' && !(gap && dry(b))
  })
}
// A missing middle section can leave a collectable base and a separate crown.
// Require a supported vertical stump, clear pickup space and a matching crown.
function remnant(bot,p,name) {
  const read = q => bot.blockAt(q,false)
  const log = read(p)
  const floor = read(p.offset(0,-1,0))
  if (!treeLog(name) || log?.name!==name || log.getProperties?.().axis!=='y' ||
      !['sand','red_sand','dirt','grass_block','rooted_dirt','podzol','moss_block'].includes(floor?.name) ||
      classify(floor,'floor')!=='clear') return false
  const neighbors = [[1,0],[-1,0],[0,1],[0,-1]]
  if (!neighbors.every(([x,z])=>read(p.offset(x,0,z))?.name==='air')) return false
  for (let i=1;i<=5;i++) {
    const q = p.offset(0,i,0)
    const b = read(q)
    if (b?.name==='air') continue
    if (i<3 || b?.name!==name) return false
    const sides = neighbors.map(([x,z])=>read(q.offset(x,0,z)))
    const around = [...sides,read(q.offset(0,1,0))]
    return around.some(dry) && around.every(v=>dry(v)||v?.name==='air'||v?.name===name)
  }
  return false
}
module.exports = {treeLog, pickupColumn, overhead, obstructed, remnant}
