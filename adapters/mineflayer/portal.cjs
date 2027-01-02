'use strict'
// Put up the frame of a portal and light it. Where it goes is decided by the planner, which chooses from what `spots` finds.
// The frame stands across the way he faces: two blocks in the ground, three on each side, two on top. The corners can be anything.
const {Vec3} = require('vec3')
const {classify} = require('./terrain.cjs')
const {is} = require('./knowledge.cjs')
const {center} = require('./navigate.cjs')
const {spade, soft, choose} = require('./mine.cjs')
const reach = 12
const read = (bot,p) => bot.blockAt(p,false)
const at = p => [p.x,p.y,p.z]
const sides = [[1,0],[-1,0],[0,1],[0,-1]]
const cube = b => classify(b,'floor') === 'clear' && !is('gravity',b)
const free = b => is('open',b) || classify(b,'feet') === 'trial' && !/_sapling$|^wheat$|torch$|_sign$/.test(b?.name ?? '')
const held = (bot,name) => bot.inventory.items().find(i => i.name === name)
const ready = bot => bot.game.dimension === 'overworld' && bot.game.gameMode === 'survival' && bot.entity.onGround && !bot.currentWindow

// `base` is the left one of the two places he walks through, at his feet, and `way` where that row goes on. He stands before it.
function plan(base, way) {
  const [x,z] = way, on = (n,h) => base.offset(x*n,h,z*n)
  return {
    sill:[on(0,-1),on(1,-1)],
    frame:[on(0,-1),on(1,-1),on(-1,0),on(-1,1),on(-1,2),on(2,0),on(2,1),on(2,2),on(0,3),on(1,3)],
    helper:on(-1,3), inside:[0,1].flatMap(n => [0,1,2].map(h => on(n,h))), stand:base.offset(-z,0,x)
  }
}

// Level natural ground with the open sky's room above it, with a free row before and behind it.
function fits(bot, base, way) {
  const [x,z] = way
  for (let n=-2;n<=3;n++) for (const d of [-2,-1,0,1]) {
    const p = base.offset(x*n+z*d,0,z*n-x*d)
    if (!is('field_soil',read(bot,p.offset(0,-1,0))) && !is('rock',read(bot,p.offset(0,-1,0))) || !cube(read(bot,p.offset(0,-1,0)))) return false
    for (let h=0;h<5;h++) if (!(h < 2 ? free : b => is('open',b))(read(bot,p.offset(0,h,0)))) return false
  }
  // Lava near it would set him on fire on the way out.
  for (let i=-6;i<=6;i++) for (let j=-6;j<=6;j++) for (let h=-2;h<=2;h++) if (read(bot,base.offset(i,h,j))?.name === 'lava') return false
  return [0,1].every(n => cube(read(bot,base.offset(x*n,-2,z*n))))
}
function spots(bot) {
  const here = bot.entity.position.floored(), found = []
  for (let x=-reach;x<=reach;x++) for (let z=-reach;z<=reach;z++) for (let y=-3;y<=3;y++) {
    const p = here.offset(x,y,z)
    if (!free(read(bot,p)) || !cube(read(bot,p.offset(0,-1,0)))) continue
    for (const way of [[1,0],[0,1]]) if (fits(bot,p,way)) found.push({base:at(p),way,stand:at(plan(p,way).stand)})
  }
  return found.sort((a,b) => here.distanceTo(new Vec3(...a.base))-here.distanceTo(new Vec3(...b.base))).slice(0,64)
}

const point = p => Array.isArray(p) && p.length === 3 && p.every(Number.isSafeInteger)
const given = ({base,way}) => {
  if (!point(base) || !sides.slice(0,4).some(s => s.join() === way?.join())) throw Error('invalid-command')
  return plan(new Vec3(...base),way)
}

// Put a block into an empty place, against one that is there already.
async function put(bot, name, p, signal) {
  for (let tries=0;tries<3 && read(bot,p)?.name !== name;tries++) {
    signal.throwIfAborted()
    const item = held(bot,name), d = [[0,-1,0],[1,0,0],[-1,0,0],[0,0,1],[0,0,-1]].map(n => new Vec3(...n)).find(n => read(bot,p.plus(n))?.boundingBox === 'block')
    if (!item || !d) return false
    if (bot.heldItem?.slot !== item.slot) await bot.equip(item,'hand')
    await bot.lookAt(p.plus(d).offset(.5,.5,.5).minus(d.scaled(.5)),true)
    try { await bot.placeBlock(read(bot,p.plus(d)),d.scaled(-1)) } catch { /* Judged by the block itself. */ }
    await bot._syncWindow?.(bot.inventory)
    if (read(bot,p)?.name !== name) await bot.waitForTicks(5)
  }
  return read(bot,p)?.name === name
}

// Build as much of it as he has obsidian for. What stands already is left as it is. Return how much is still missing.
async function build(bot, request, signal, halted=() => false) {
  const {sill,frame,helper,inside,stand} = given(request), here = bot.entity.position.floored()
  if (!ready(bot) || !here.equals(stand)) throw Error('start-mismatch')
  await center(bot,signal)
  const missing = () => frame.filter(p => read(bot,p)?.name !== 'obsidian').length
  for (const p of frame) {
    signal.throwIfAborted()
    if (halted()) break
    const b = read(bot,p)
    if (b?.name === 'obsidian') continue
    if (!held(bot,'obsidian')) break
    if (!is('open',b)) {
      // Only the ground he puts the sill into, or a plant.
      if (!sill.some(q => q.equals(p)) && !free(b)) throw Error('unsafe-target')
      if (soft(b) || free(b)) await spade(bot)
      else {
        const tool = choose(bot.inventory.items().filter(i => i.name.endsWith('_pickaxe') && b.canHarvest(i.type)))
        if (!tool) break
        await bot.equip(tool,'hand')
      }
      await bot.lookAt(p.offset(.5,free(b) ? .3 : 1,.5),true)
      await bot.dig(b,true)
    }
    // The top has nothing to hold on to without a block in the corner.
    if (p.equals(frame[8]) && is('open',read(bot,helper)) &&
        !await put(bot,held(bot,'cobblestone') ? 'cobblestone' : 'dirt',helper,signal)) break
    if (!await put(bot,'obsidian',p,signal)) break
  }
  for (const p of inside) if (!is('open',read(bot,p)) && free(read(bot,p))) { await bot.lookAt(p.offset(.5,.3,.5),true); await bot.dig(read(bot,p),'ignore') }
  return {missing:missing()}
}

// Strike fire inside the frame, from before it.
async function light(bot, request, signal) {
  const {sill,frame,inside,stand} = given(request), tool = held(bot,'flint_and_steel')
  if (!ready(bot) || !tool || !bot.entity.position.floored().equals(stand)) throw Error('start-mismatch')
  const lit = () => inside.every(p => read(bot,p)?.name === 'nether_portal')
  if (lit()) return {lit:true}
  if (!frame.every(p => read(bot,p)?.name === 'obsidian') || !inside.every(p => is('open',read(bot,p)))) return {lit:false}
  await center(bot,signal)
  for (let tries=0;tries<3 && !lit();tries++) {
    await bot.equip(held(bot,'flint_and_steel'),'hand')
    await bot.lookAt(sill[0].offset(.5,1,.5),true)
    signal.throwIfAborted()
    await bot.activateBlock(read(bot,sill[0]),new Vec3(0,1,0))
    for (let i=0;i<20 && !lit();i++) await bot.waitForTicks(1)
  }
  return {lit:lit()}
}
module.exports = {plan, fits, spots, build, light}
