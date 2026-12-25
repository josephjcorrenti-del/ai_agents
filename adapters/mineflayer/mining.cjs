'use strict'
const {safeGround} = require('./ground.cjs')
const {classify} = require('./terrain.cjs')
const {is, current, gatherRule, gatheredBy} = require('./knowledge.cjs')
const sides = [[1,0],[-1,0],[0,1],[0,-1]]

// Preserve rarer tools and leave a use in reserve. Reject modified drops.
function tools(bot) {
  const choices = []
  const order = Object.values(current().tools).flat()
  for (const item of bot.inventory?.items?.() || []) {
    if (!order.includes(item.name)) continue
    const used = item.durabilityUsed
    if (!Number.isInteger(used) || used < 0 || !Number.isInteger(item.maxDurability) ||
        used >= item.maxDurability || item.enchants?.length !== 0 ||
        item.componentMap?.has('enchantments') || item.componentMap?.has('unbreakable')) continue
    choices.push({name:item.name, remaining:item.maxDurability-used, slot:item.slot})
  }
  return choices.sort((a,b)=>order.indexOf(a.name)-order.indexOf(b.name) || b.remaining-a.remaining)
}

function checkTool(bot,plan,block) {
  const held = bot.heldItem
  if (!held || held.name !== plan.tool.name || !block.canHarvest(held.type) ||
      !tools(bot).some(t=>t.slot===held.slot && t.remaining===plan.tool.remaining)) {
    throw Error('tool-changed')
  }
}

async function equip(bot,plan,signal) {
  const t = plan.tool
  const match = tools(bot).find(i=>i.name===t?.name && i.remaining===t.remaining && i.remaining>1)
  if (!match || !plan.daylightOnly || !plan.expectedStock) throw Error('tool-changed')
  if (bot.heldItem?.slot !== match.slot) {
    await bot.equip(bot.inventory.slots[match.slot],'hand')
    signal.throwIfAborted()
  }
}

const sources = () => gatheredBy('mine').map(item=>gatherRule(item).source)
function exposed(bot,p,source) {
  const read = q=>bot.blockAt(q,false)
  const air = q=>read(q)?.name==='air'
  return (source ? [source] : sources()).includes(read(p)?.name) && air(p.offset(0,1,0)) && air(p.offset(0,2,0)) &&
    classify(read(p.offset(0,-1,0)),'floor')==='clear' &&
    sides.every(([x,z])=>{
      const q=p.offset(x,0,z)
      return air(q) || is('exposed_neighbor',read(q))
    })
}

// A stationary side cut may expose stone without consuming the player's floor.
// Sample the exposed face, not only the block center. A low side face can
// be visible beneath an overhanging block even when its center is hidden.
// `refused` lists points that turned out to show another block, as happens along an edge.
function sideAim(bot,p,refused=[]) {
  const eye=bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0)
  const base=bot.entity.position.floored()
  const dx=base.x-p.x, dz=base.z-p.z
  const points=[p.offset(.5,.5,.5)]
  for (const h of [.1,.5,.9]) for (const t of [.5,.2,.8]) {
    points.push(p.offset(dx ? (dx>0?.99:.01) : t,h,dz ? (dz>0?.99:.01) : t))
  }
  let hit=null, reachable=false
  for (const point of points) {
    if (refused.some(r=>r.equals(point))) continue
    const delta=point.minus(eye)
    if (delta.norm()>4) continue
    reachable=true
    const block=bot.world?.raycast(eye,delta.normalize(),4)
    if (block?.position.equals(p)) return {point}
    if (!hit && block?.position) hit=[block.position.x,block.position.y,block.position.z]
  }
  return {reason:reachable?'no-sight':'out-of-reach',hit}
}
function sideCutReport(bot,p,source) {
  const base=bot.entity.position.floored(), read=q=>bot.blockAt(q,false)
  const dy=p.y-base.y
  const safe=b=>is('side_cut_neighbor',b)
  const block=read(p)
  const report={position:[p.x,p.y,p.z],block:block?.name ?? 'unloaded'}
  const reject=(reason,at)=>({...report,reason,...(at?{neighbor:[at.x,at.y,at.z],neighborBlock:read(at)?.name ?? 'unloaded'}:{})})
  if (dy<0 || dy>1 || Math.abs(p.x-base.x)+Math.abs(p.z-base.z)!==1) return reject('not-adjacent')
  if (!(source ? [source] : sources()).includes(block?.name)) return reject('not-source')
  if (!bot.canDigBlock(block)) return reject('cannot-dig')
  const floor=base.offset(0,-1,0)
  if (classify(read(floor),'floor')!=='clear') return reject('unsafe-footing',floor)
  for (const q of [p.offset(0,1,0),p.offset(0,-1,0),...sides.map(([x,z])=>p.offset(x,0,z))]) {
    if (!safe(read(q))) return reject('unsafe-neighbor',q)
  }
  const aim=sideAim(bot,p)
  if (!aim.point) return {...reject(aim.reason),hit:aim.hit}

  return {...report,reason:'accepted'}
}
function sideCut(bot,p,source) { return sideCutReport(bot,p,source).reason==='accepted' }

function options(bot,map) {
  const available=tools(bot)
  if (!available.length) return {tools:[],cuts:[]}
  const center=bot.entity.position.floored()
  const cuts=[], adjacent=[]
  for (let z=-5;z<=5;z++) for (let x=-5;x<=5;x++) {
    const cell=map.rows[z+5][x+5]
    if (cell!=='.' && cell!=='+') continue
    const ground=cell==='.'
    const p=center.offset(x,ground?-1:0,z)
    const block=bot.blockAt(p,false)?.name
    if (!sources().includes(block) || (!ground && !exposed(bot,p))) continue
    const stands=[]
    for (const [dx,dz] of sides) {
      if (map.rows[z+5+dz]?.[x+5+dx]!=='.') continue
      const stand=center.offset(x+dx,0,z+dz)
      const pos=stand.equals(center)?bot.entity.position:stand.offset(.5,0,.5)
      if (ground ? safeGround(bot,p,false,pos,block) : pos.distanceTo(stand.offset(.5,0,.5))<=.25) {
        stands.push([stand.x,stand.z])
      }
    }
    if (stands.length) cuts.push({position:[p.x,p.y,p.z],ground,stands,block})
  }
  for (const [dx,dz] of sides) for (const dy of [1,0]) {
    const p=center.offset(dx,dy,dz)
    const report=sideCutReport(bot,p)
    adjacent.push(report)
    if (report.reason==='accepted' && !cuts.some(c=>c.position.join() === [p.x,p.y,p.z].join()))
      cuts.push({position:[p.x,p.y,p.z],ground:false,side:true,stands:[[center.x,center.z]],block:report.block})
  }
  return {tools:available,cuts,adjacent}
}
module.exports={tools,options,equip,checkTool,exposed,sideCut,sideCutReport,sideAim}
