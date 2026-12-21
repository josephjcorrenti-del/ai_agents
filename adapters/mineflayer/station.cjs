'use strict'
const {Vec3} = require('vec3')
const {classify} = require('./terrain.cjs')
const dirs = [[1,0],[0,1],[-1,0],[0,-1]]
const coords = p => [p.x,p.y,p.z]
const read = (bot,p) => bot.blockAt(p,false)

function visible(bot,p) {
  const eye = bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0)
  const delta = p.offset(.5,.5,.5).minus(eye)
  return delta.norm() <= 4 && !!bot.world.raycast(eye,delta.normalize(),4)?.position.equals(p)
}

function site(bot,p) {
  const base = bot.entity.position.floored()
  const air = q => read(bot,q)?.name === 'air'
  const level = q => classify(read(bot,q.offset(0,-1,0)),'floor') === 'clear' &&
    air(q) && air(q.offset(0,1,0))
  if (p.y !== base.y || Math.abs(p.x-base.x)+Math.abs(p.z-base.z) !== 1 ||
      !level(p) || !level(base) || !['sand','red_sand','stone','grass_block','dirt','terracotta','sandstone']
        .includes(read(bot,p.offset(0,-1,0))?.name)) return false
  const pos = bot.entity.position
  if (Math.abs(pos.x-p.x-.5)<.85 && Math.abs(pos.z-p.z-.5)<.85) return false
  if (Object.values(bot.entities ?? {}).some(e => e !== bot.entity && e.position &&
      e.position.distanceTo(p.offset(.5,.5,.5)) < 1.4)) return false
  // Leave a route on both sides of the station and another exit from the player.
  return dirs.every(([x,z]) => level(p.offset(x,0,z))) &&
    dirs.filter(([x,z]) => level(base.offset(x,0,z))).length >= 3
}

function stations(bot, hints=[]) {
  const here = bot.entity.position.floored()
  const records = []
  const known = new Map(hints.map(h => [h.position.join(),h]))
  for (let x=-5;x<=5;x++) for (let z=-5;z<=5;z++) for (let y=-1;y<=1;y++) {
    const pos = here.offset(x,y,z)
    const block = read(bot,pos)
    const old = known.get(coords(pos).join())
    if (!block || (!old && block.name !== 'crafting_table')) continue
    const present = block.name === 'crafting_table'
    records.push({position:coords(pos),present,reachable:present && visible(bot,pos),
      site_id:old?.site_id ?? null})
  }
  const table = records.filter(r => r.present).sort((a,b) =>
    Number(b.reachable)-Number(a.reachable) ||
    Number(known.has(b.position.join()))-Number(known.has(a.position.join())) ||
    here.distanceTo(new Vec3(...a.position))-here.distanceTo(new Vec3(...b.position)))[0]
  const spot = !table && dirs.map(([x,z])=>here.offset(x,0,z)).find(p=>site(bot,p))
  return {stations:records,table:table ?? null,spot:spot ? coords(spot) : null}
}

async function place(bot,plan,signal,matches) {
  const pos = new Vec3(...plan.position)
  const check = () => {
    signal.throwIfAborted()
    if (bot.time?.isDay !== true) throw Error('daylight-required')
    if (bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' ||
        !bot.entity.onGround || bot.health < plan.minimumHealth || !matches(bot,plan.before) ||
        bot.currentWindow || bot.inventory.selectedItem || !site(bot,pos) || stations(bot).table) {
      throw Error('placement-blocked')
    }
  }
  check()
  const item = bot.inventory.items().find(i=>i.name==='crafting_table')
  if (!item) throw Error('placement-blocked')
  await bot.equip(item,'hand')
  const floor = pos.offset(0,-1,0)
  await bot.lookAt(floor.offset(.51,1,.5),true)
  check()
  if (bot.heldItem?.name !== 'crafting_table' || !bot.blockAtCursor(4)?.position.equals(floor)) {
    throw Error('placement-blocked')
  }
  await bot.placeBlock(read(bot,floor),new Vec3(0,1,0))
  await bot._syncWindow(bot.inventory)
  if (read(bot,pos)?.name !== 'crafting_table' || !matches(bot,plan.after) || !visible(bot,pos)) {
    throw Error('placement-unconfirmed')
  }
}

module.exports = {stations,place,visible,site}
