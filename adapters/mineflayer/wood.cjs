'use strict'
const {classify} = require('./terrain.cjs')
const {is, gatherRule} = require('./knowledge.cjs')
const treeLog = name => gatherRule(name)?.rule === 'adjacent_trunk'
const dry = b => is('leaves',b) && String(b.getProperties?.().waterlogged)==='false'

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
// What the player sees when looking straight at a block, outside the sampled view.
function inSight(bot,p) {
  const eye = bot.entity.position.offset(0,bot.entity.eyeHeight||1.62,0)
  return [[.5,.5],[.01,.5],[.99,.5],[.5,.01],[.5,.99]].some(([x,z]) => [.5,.1,.9].some(y => {
    const ray = p.offset(x,y,z).minus(eye)
    const range = ray.norm()+.2  // normalize mutates the vector.
    return !!bot.world?.raycast(eye,ray.normalize(),range)?.position.equals(p)
  }))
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
// On a slope the base may continue a few blocks below the player before reaching soil.
// Require a supported vertical stump, clear pickup space and a matching crown.
function remnant(bot,p,name) {
  const read = q => bot.blockAt(q,false)
  const sides = q => [[1,0],[-1,0],[0,1],[0,-1]].map(([x,z])=>read(q.offset(x,0,z)))
  const vertical = b => b?.name===name && b.getProperties?.().axis==='y'
  if (!treeLog(name) || !vertical(read(p))) return false
  let root = p.offset(0,-1,0)
  for (let i=0;i<3 && vertical(read(root));i++) root = root.offset(0,-1,0)
  const floor = read(root)
  if (!is('stump_soil',floor) || classify(floor,'floor')!=='clear') return false
  if (!sides(p).every(b=>classify(b,'feet')!=='blocked' || is('stump_soil',b))) return false
  for (let i=1;i<=5;i++) {
    const q = p.offset(0,i,0)
    const b = read(q)
    if (b?.name==='air' || (i===1 && vertical(b))) continue
    if (i<3 || b?.name!==name) return false
    if (![...sides(q),read(q.offset(0,1,0))].every(v=>dry(v)||v?.name==='air'||v?.name===name)) return false
    // Branching oaks keep their leaves a block or two away from the trunk.
    for (let x=-2;x<=2;x++) for (let y=0;y<=2;y++) for (let z=-2;z<=2;z++) {
      if (dry(read(q.offset(x,y,z)))) return true
    }
    return false
  }
  return false
}
module.exports = {treeLog, pickupColumn, overhead, obstructed, remnant, dry, inSight}
