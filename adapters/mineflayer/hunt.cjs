'use strict'
// Notice animals that may be hunted, and strike one. Which one, and whether to, is decided by the planner.
const {current} = require('./knowledge.cjs')
const {dropsNearby} = require('./harvest.cjs')
const {aim} = require('./station.cjs')
const {wild} = require('./trim.cjs')
const sight = 48
const arm = 3
const eye = bot => bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0)
const middle = e => e.position.offset(0,(e.height ?? 1.3)/2,0)

function visible(bot, entity) {
  const from = eye(bot), way = middle(entity).minus(from), far = way.norm()
  return far < .1 || !bot.world?.raycast(from,way.normalize(),far)
}

// Someone else's animal: named, or standing by a fence. A baby is spared as well.
function spared(bot, entity) {
  const keys = bot.registry.entitiesByName[entity.name]?.metadataKeys ?? []
  const meta = name => entity.metadata?.[keys.indexOf(name)]
  if (meta('baby') || meta('custom_name')) return true
  const at = entity.position.floored(), {pens} = current()
  for (let x=-3;x<=3;x++) for (let z=-3;z<=3;z++) for (let y=-1;y<=1;y++) {
    if (pens.some(end => bot.blockAt(at.offset(x,y,z),false)?.name.endsWith(end))) return true
  }
  return false
}

// What an animal gives, or null when it is not to be hunted.
function yields(bot, entity) {
  const keys = bot.registry.entitiesByName[entity.name]?.metadataKeys ?? []
  for (const [item,rule] of Object.entries(current().gather)) {
    if (rule.rule !== 'hunt' || rule.animal !== entity.name) continue
    // The low four bits are the colour, the next one means shorn.
    const coat = Number(entity.metadata?.[keys.indexOf('wool')] ?? 0)
    if (rule.color !== undefined && (coat&31) !== rule.color) continue
    return spared(bot,entity) ? null : item
  }
  return null
}

// Where the blocks are that an animal stands on. It rests on more than one when it is near an edge.
function perch(bot, entity) {
  const seen = new Map()
  for (const dx of [-.44,.44]) for (const dz of [-.44,.44]) {
    const p = entity.position.offset(dx,-.05,dz).floored(), block = bot.blockAt(p,false)
    if (block && block.name !== 'air') seen.set(p.toString(),p)
  }
  return [...seen.values()]
}

// Cut the leaves an animal stands on until it is within reach. Natural leaves only, and never those he stands on himself.
async function shake(bot, {target,item}, signal, halted=() => false) {
  const animal = bot.entities[target], health = bot.health, leaves = new Set()
  if (!Number.isInteger(target) || !animal || yields(bot,animal) !== item) throw Error('target-lost')
  const floor = bot.entity.position.floored().offset(0,-1,0)
  const near = () => middle(animal).distanceTo(eye(bot)) <= arm && visible(bot,animal)
  let cut = 0
  for (let turn=0;turn<24 && cut<12 && !near();turn++) {
    signal.throwIfAborted()
    if (halted() || !bot.entities[target]) break
    if (bot.health < health) throw Error('health-dropped')
    const under = perch(bot,animal)
    if (!under.length) { await bot.waitForTicks(4); continue } // Still falling.
    if (!under.every(p => wild(bot.blockAt(p,false)))) break
    let at = under.find(p => aim(bot,p))
    if (!at) {
      // Other leaves may be in front of them.
      const from = eye(bot), way = under[0].offset(.5,.5,.5).minus(from)
      const hit = bot.world?.raycast(from,way.normalize(),4)
      at = hit?.position
      if (!at || !wild(bot.blockAt(at,false)) || !aim(bot,at)) break
    }
    await bot.lookAt(aim(bot,at),true)
    // At an edge the view may rest on the block beside it.
    const block = bot.blockAtCursor(4)
    if (!wild(block) || block.position.equals(floor)) break
    const {name} = block
    await bot.dig(block,'ignore')
    leaves.add(name)
    cut++
    await bot.waitForTicks(4)
  }
  if (!cut && !near()) throw Error('target-lost')
  const {x,y,z} = animal.position
  return {cut,leaves:[...leaves],reached:near(),at:[x,y,z].map(n => Math.round(n*10)/10)}
}

function herd(bot) {
  const here = bot.entity.position
  return Object.values(bot.entities ?? {}).filter(e => e !== bot.entity && e.position && e.position.distanceTo(here) <= sight)
    .sort((a,b) => a.position.distanceTo(here)-b.position.distanceTo(here)).map(e => [e,yields(bot,e)])
    .filter(([e,item]) => item && visible(bot,e)).slice(0,16)
    .map(([e,item]) => ({id:e.id,item,perched:perch(bot,e).some(p => wild(bot.blockAt(p,false))),position:[e.position.x,e.position.y,e.position.z].map(n => Math.round(n*10)/10)}))
}

// Hit one animal while it stays in reach. Never follows it.
async function strike(bot, {target,item,weapon}, signal, halted=() => false) {
  const {weapons} = current()
  if (!Number.isInteger(target) || weapon !== null && !Object.hasOwn(weapons,weapon)) throw Error('invalid-command')
  const animal = bot.entities[target]
  if (!animal || yields(bot,animal) !== item) throw Error('target-lost')
  const tool = weapon && bot.inventory.items().find(i => i.name === weapon)
  if (tool) await bot.equip(tool,'hand')
  const pause = Math.max(10,tool ? weapons[weapon].cooldown : 5)
  let hits = 0, ready = 0, killed = false
  const died = e => { if (e.id === target) killed = true }
  bot.on('entityDead',died)
  try {
    for (let tick=0;tick<200 && !killed;tick++) {
      signal.throwIfAborted()
      if (!bot.entities[target]) { killed = hits > 0; break }
      if (halted() || middle(animal).distanceTo(eye(bot)) > arm || !visible(bot,animal)) break
      await bot.lookAt(middle(animal),true)
      if (tick >= ready) { bot.attack(animal); hits++; ready = tick+pause }
      await bot.waitForTicks(1)
    }
    // A last hit is confirmed a moment later, and drops need time to land.
    await bot.waitForTicks(killed ? 15 : 5)
  } finally { bot.removeListener('entityDead',died) }
  if (!hits) throw Error('target-lost')
  return {hits,killed,drops:dropsNearby(bot)}
}
module.exports = {herd, strike, shake}
