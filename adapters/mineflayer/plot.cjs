'use strict'
// Lay out a new field: a square of soil around a hole with water. Where, how big and for which crop is decided by the planner.
const {Vec3} = require('vec3')
const {is} = require('./knowledge.cjs')
const {classify} = require('./terrain.cjs')
const {visible, eye} = require('./crops.cjs')
const half = 2 // Blocks from the water to the edge. Water reaches four.
const reach = 12
const arm = 4.4
const soil = ['grass_block','dirt']
const read = (bot,p) => bot.blockAt(p,false)
const cube = b => b?.boundingBox === 'block' && !is('gravity',b)
const free = b => is('open',b) || classify(b,'feet') === 'trial' && !b.name.endsWith('_sapling')
const held = (bot,test) => bot.inventory.items().find(i => test(i.name))
const until = async (bot, test, ticks=20) => { for (let i=0;i<ticks && !test();i++) await bot.waitForTicks(1); return test() }

// Level natural ground with nothing on it, one block wider than the field on every side. `p` is where the middle plant would be.
function level(bot, p) {
  if (!cube(read(bot,p.offset(0,-2,0)))) return false
  for (let y=1;y<5;y++) if (!is('open',read(bot,p.offset(0,y,0)))) return false
  for (let x=-half-1;x<=half+1;x++) for (let z=-half-1;z<=half+1;z++) {
    if (!soil.includes(read(bot,p.offset(x,-1,z))?.name) || !free(read(bot,p.offset(x,0,z))) || !free(read(bot,p.offset(x,1,z)))) return false
  }
  return true
}
function beds(bot) {
  const here = bot.entity.position.floored(), found = []
  for (let x=-reach;x<=reach;x++) for (let z=-reach;z<=reach;z++) for (let y=-4;y<=4;y++) {
    const p = here.offset(x,y,z)
    if (level(bot,p) && visible(bot,p)) found.push(p)
  }
  return found.sort((a,b) => a.distanceTo(here)-b.distanceTo(here)).slice(0,64).map(p => [p.x,p.y,p.z])
}

async function clear(bot, p) {
  const plant = read(bot,p)
  if (is('open',plant)) return true
  if (classify(plant,'feet') !== 'trial') return false
  await bot.lookAt(p.offset(.5,.3,.5),true)
  await bot.dig(plant,'ignore')
  return is('open',read(bot,p))
}

// Fill the bucket at the nearest open water that stands still.
async function scoop(bot, signal) {
  const bucket = held(bot,n => n === 'bucket'), here = bot.entity.position.floored(), from = eye(bot), springs = []
  if (!bucket) throw Error('harvest-precondition')
  for (let x=-4;x<=4;x++) for (let z=-4;z<=4;z++) for (let y=-3;y<=1;y++) {
    const p = here.offset(x,y,z), b = read(bot,p), at = p.offset(.5,.8,.5)
    if (b?.name !== 'water' || Number(b.getProperties().level) !== 0 || at.distanceTo(from) > arm) continue
    if (!bot.world.raycast(from,at.minus(from).normalize(),at.distanceTo(from))) springs.push(at)
  }
  await bot.equip(bucket,'hand')
  for (const at of springs.sort((a,b) => a.distanceTo(from)-b.distanceTo(from)).slice(0,4)) {
    signal.throwIfAborted()
    await bot.lookAt(at,true)
    await bot.waitForTicks(2)
    bot.activateItem()
    if (await until(bot,() => !!held(bot,n => n === 'water_bucket'))) return 1
  }
  return 0
}

// Dig the hole and pour the water in, from a place right beside it.
async function pour(bot, p, signal) {
  const ground = p.offset(0,-1,0), bucket = held(bot,n => n === 'water_bucket')
  if (!bucket) throw Error('harvest-precondition')
  if (read(bot,ground)?.name === 'water') return 1
  const rim = [[1,0],[-1,0],[0,1],[0,-1]].every(([x,z]) => cube(read(bot,ground.offset(x,0,z))) || read(bot,ground.offset(x,0,z))?.name === 'farmland')
  if (!rim || !cube(read(bot,ground.offset(0,-1,0))) || bot.entity.position.floored().equals(p) || !await clear(bot,p)) throw Error('unsafe-target')
  if (!is('open',read(bot,ground))) {
    if (!soil.includes(read(bot,ground)?.name)) throw Error('unsafe-target')
    await bot.lookAt(ground.offset(.5,1,.5),true)
    await bot.dig(read(bot,ground),true)
  }
  signal.throwIfAborted()
  await bot.equip(held(bot,n => n === 'water_bucket'),'hand')
  await bot.lookAt(ground.offset(.5,0,.5),true)
  await bot.waitForTicks(2)
  bot.activateItem()
  return Number(await until(bot,() => read(bot,ground)?.name === 'water'))
}

async function till(bot, places, signal, halted) {
  const hoe = held(bot,n => n.endsWith('_hoe'))
  if (!hoe) throw Error('harvest-precondition')
  let done = 0
  for (const p of places) {
    signal.throwIfAborted()
    if (halted()) break
    const ground = p.offset(0,-1,0)
    if (read(bot,ground)?.name === 'farmland') { done++; continue }
    if (!soil.includes(read(bot,ground)?.name) || p.distanceTo(eye(bot)) > arm+1 || !await clear(bot,p)) continue
    if (!bot.heldItem?.name.endsWith('_hoe')) await bot.equip(held(bot,n => n.endsWith('_hoe')) ?? hoe,'hand')
    await bot.activateBlock(read(bot,ground),new Vec3(0,1,0))
    if (await until(bot,() => read(bot,ground)?.name === 'farmland',12)) done++
  }
  return done
}

async function lay(bot, {step,targets=[]}, signal, halted=() => false) {
  if (!['scoop','pour','till'].includes(step) || !Array.isArray(targets) || targets.length > 32 || (step === 'pour') !== (targets.length === 1 && step === 'pour') ||
      !targets.every(p => Array.isArray(p) && p.length === 3 && p.every(Number.isSafeInteger))) throw Error('invalid-command')
  if (bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' || !bot.entity.onGround || bot.currentWindow) throw Error('harvest-precondition')
  const places = targets.map(p => new Vec3(...p))
  return step === 'scoop' ? scoop(bot,signal) : step === 'pour' ? pour(bot,places[0],signal) : till(bot,places,signal,halted)
}
module.exports = {beds, level, lay, half}
