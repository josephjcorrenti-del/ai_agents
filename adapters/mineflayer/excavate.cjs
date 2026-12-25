'use strict'
const {classify} = require('./terrain.cjs')
const {elevation, clear} = require('./elevation.cjs')
const {tools,sideAim} = require('./mining.cjs')
const {matches} = require('./craft.cjs')
const {is,gatherRule,gatheredBy} = require('./knowledge.cjs')
const axes = {north:[0,-1],east:[1,0],south:[0,1],west:[-1,0]}
const reverse = {north:'south',south:'north',east:'west',west:'east'}
const stable = b => is('excavation_stable',b)
const gravity = b => is('gravity',b)
const air = b => is('open',b)
const plant = b => classify(b,'feet') === 'trial' // No collision, and it falls with its soil.
const open = b => air(b) || plant(b)
const dry = b => open(b) || stable(b)
function stepPlan(bot, start, direction, diagnostics = []) {
  const [dx,dz] = axes[direction]
  const end = start.offset(dx,-1,dz)
  const read = p => bot.blockAt(p,false)
  const cuts = [end.offset(0,3,0),end.offset(0,2,0),end.offset(0,1,0),end]
  const reject = (reason,p) => { diagnostics.push({direction,reason,position:[p.x,p.y,p.z],block:read(p)?.name ?? 'unknown'}); return null }
  for (const p of [end.offset(0,-1,0),end.offset(0,-2,0)]) {
    if (classify(read(p),'floor') !== 'clear') return reject('unsafe-floor',p)
  }
  // Clear a bounded, open column from the top down; never dig beneath
  // a gravity block. Unknown or taller columns remain excluded.
  let roof=end.offset(0,4,0)
  const extra=[]
  while (gravity(read(roof)) && extra.length<3) {
    extra.push(roof)
    roof=roof.offset(0,1,0)
  }
  if (extra.length ? !air(read(roof)) : !dry(read(roof))) return reject('unstable-roof',roof)
  cuts.unshift(...extra.reverse())
  for (const p of cuts) {
    const b = read(p)
    if (!open(b) && !stable(b) && !gravity(b)) return reject('unsupported-cut',p)
    for (const [x,z] of Object.values(axes)) {
      const side = p.offset(x,0,z)
      // Sand beside the cut is supported, but never permit fluid or unknown blocks.
      const n = read(side)
      if (!dry(n) && !gravity(n)) return reject('unsafe-side',side)
    }
  }
  return {end,cuts}
}
// Find a bounded, currently climbable exit, not a speculative underground route.
function ascent(bot, start, limit=5) {
  const exit = p => Object.values(axes).filter(([x,z])=>{
    const q=p.offset(x,0,z)
    return classify(bot.blockAt(q.offset(0,-1,0),false),'floor')==='clear' &&
      open(bot.blockAt(q,false)) && open(bot.blockAt(q.offset(0,1,0),false))
  }).length >= 3
  if (exit(start)) return []
  const queue=[{p:start,path:[]}]
  while (queue.length) {
    const {p,path}=queue.shift()
    if (path.length>=limit) continue
    for (const [direction,[x,z]] of Object.entries(axes)) {
      const end=p.offset(x,1,z)
      if (!clear(bot,p,end,true)) continue
      const next=[...path,direction]
      if (exit(end)) return next
      queue.push({p:end,path:next})
    }
  }
  return null
}
async function excavate(bot, plan, signal) {
  const home = bot.entity.position.floored(), health = bot.health
  const item = plan.item ?? gatheredBy('mine')[0], source = gatherRule(item)?.source
  if (!source) throw Error('invalid-command')
  const count = () => bot.inventory.items().filter(i=>i.name===item).reduce((n,i)=>n+i.count,0)
  const before = count(), steps=[], diagnostics=[], removed={}
  let reason = "depth-limit"
  if (!Number.isInteger(plan.maxDepth) || plan.maxDepth<1 || plan.maxDepth>5 || !matches(bot,plan.expectedStock) ||
      bot.game.dimension!=='overworld' || bot.game.gameMode!=='survival' || !bot.entity.onGround ||
      bot.entity.position.distanceTo(home.offset(.5,0,.5))>.25 || health<plan.minimumHealth) throw Error('excavation-precondition')
  const check = () => {signal.throwIfAborted(); if (bot.health<health || bot.food<8 || !bot.entity.onGround || bot.time?.isDay!==true) throw Error('excavation-interrupted')}
  const movementErrors = new Set(['route-changed','unsafe-ledge','unstable-start','outside-tolerance','stalled','walk-timeout'])
  const finish = (depth, recovered, reason, direction) => ({depth,collected:count()-before,reason,diagnostics,removed,direction,recovered})
  // Take visible source blocks from the walls around one stance, never its floor or
  // the way out. Do not open unknown, fluid or gravity boundaries.
  const mineWalls = async (base,levels,way) => {
    for (const level of levels) for (const [direction,[x,z]] of Object.entries(axes)) {
      if (count()-before>=plan.quantity) return
      if (direction===way) continue
      check()
      const p=base.offset(x,level,z), b=bot.blockAt(p,false)
      if (b?.name!==source || !bot.canDigBlock(b)) continue
      const neighbors=[p.offset(0,1,0),p.offset(0,-1,0),...Object.values(axes).map(([a,c])=>p.offset(a,0,c))]
      if (!neighbors.every(q=>dry(bot.blockAt(q,false)))) continue
      const tool=tools(bot).find(t=>t.remaining>1), refused=[]
      let aim=sideAim(bot,p)
      if (!tool) return
      if (!aim.point) continue
      await bot.equip(bot.inventory.slots[tool.slot],'hand')
      await bot.lookAt(aim.point,true)
      while (!bot.blockAtCursor(4)?.position.equals(p) && refused.push(aim.point) < 5 && (aim=sideAim(bot,p,refused)).point) await bot.lookAt(aim.point,true)
      check()
      if (!b.canHarvest(bot.heldItem.type) || !bot.blockAtCursor(4)?.position.equals(p) || bot.blockAt(p,false)?.name!==source) continue
      const stop=()=>bot.stopDigging()
      signal.addEventListener('abort',stop,{once:true});bot.on('health',stop);bot.on('forcedMove',stop)
      try {await bot.dig(b,true)} finally {signal.removeEventListener('abort',stop);bot.off('health',stop);bot.off('forcedMove',stop)}
      check()
      if (!air(bot.blockAt(p,false))) throw Error('excavation-cut-unconfirmed')
      removed[source]=(removed[source]||0)+1
      await bot.waitForTicks(20)
    }
  }
  if (plan.recover) {
    const path=ascent(bot,home,plan.maxDepth)
    if (!path?.length) return finish(0,false,'no-verified-ascent')
    await mineWalls(home,[1],path[0])
    try {
      for (const direction of path) {check();await elevation(bot,'up',direction,signal,true)}
    } catch (error) {
      if (!movementErrors.has(error.message)) throw error
      return finish(0,false,error.message)
    }
    return finish(0,true,'recovered')
  }
  // More digging means more ground overhead. The easiest direction follows a slope down
  // its surface and never gets beneath the soil.
  const candidates = Object.keys(axes).map(direction=>{
    let start=home, depth=0, cuts=0
    for (;depth<plan.maxDepth;depth++) {
      const next=stepPlan(bot,start,direction,diagnostics)
      if (!next) break
      cuts+=next.cuts.filter(p=>!open(bot.blockAt(p,false))).length
      start=next.end
    }
    return {direction,depth,cuts}
  }).filter(c=>c.depth>0).sort((a,b)=>b.depth-a.depth || b.cuts-a.cuts)
  const direction = candidates[0]?.direction
  if (!direction) return {depth:0,collected:0,reason:'no-safe-staircase',diagnostics,removed}
  for (let depth=0;depth<plan.maxDepth && count()-before<plan.quantity;depth++) {
    check()
    const start=bot.entity.position.floored(), next=stepPlan(bot,start,direction,diagnostics)
    if (!next) {reason="unsafe-next-step";break}
    for (const p of next.cuts) {
      check()
      const b=bot.blockAt(p,false)
      if (open(b)) continue
      if (!stepPlan(bot,start,direction) || !bot.canDigBlock(b)) {reason='unreachable-cut';break}
      if (gravity(bot.blockAt(p.offset(0,1,0),false))) {reason='unstable-roof';break}
      if (is('needs_pickaxe',b)) {
        const tool=tools(bot).find(t=>t.remaining>1)
        if (!tool) throw Error('excavation-tool-unavailable')
        await bot.equip(bot.inventory.slots[tool.slot],'hand')
        if (!b.canHarvest(bot.heldItem.type)) throw Error('excavation-tool-unavailable')
      }
      check()
      await bot.lookAt(p.offset(.5,.5,.5),true)
      check()
      if (!stepPlan(bot,start,direction) || bot.blockAt(p,false)?.name !== b.name) throw Error('excavation-target-changed')
      if (!bot.blockAtCursor(4)?.position.equals(p)) {reason='cut-not-visible';break}
      const stop=()=>bot.stopDigging()
      signal.addEventListener('abort',stop,{once:true})
      bot.on('health',stop); bot.on('forcedMove',stop)
      try { await bot.dig(b,true) } finally {signal.removeEventListener('abort',stop);bot.off('health',stop);bot.off('forcedMove',stop)}
      check()
      if (!air(bot.blockAt(p,false))) throw Error('excavation-cut-unconfirmed')
      removed[b.name]=(removed[b.name] || 0)+1
      if (b.name===source) {await bot.waitForTicks(12);if (count()-before>=plan.quantity) break}
    }
    if (reason !== 'depth-limit') break
    // Do not descend after obtaining the requested material.
    await bot.waitForTicks(12)
    if (count()-before>=plan.quantity) break
    try { await elevation(bot,'down',direction,signal,true) }
    catch (error) {
      if (!movementErrors.has(error.message)) throw error
      return finish(steps.length,false,error.message,direction)
    }
    steps.push(direction)
    await bot.waitForTicks(12)
    await mineWalls(bot.entity.position.floored(),[0,1],reverse[direction])
  }
  const depth=steps.length
  try {
    while (steps.length) {check();await elevation(bot,'up',reverse[steps[steps.length-1]],signal,true);steps.pop()}
  } catch (error) {
    if (!movementErrors.has(error.message)) throw error
    return finish(depth,false,error.message,direction)
  }
  return finish(depth,bot.entity.position.floored().equals(home),count()-before>=plan.quantity?'collected':reason,direction)
}
module.exports={excavate,stepPlan,ascent}
