'use strict'
const {Vec3} = require('vec3')
const {classify} = require('./terrain.cjs')
const {is} = require('./knowledge.cjs')
const {barred} = require('./signs.cjs')
const dirs = [[1,0],[0,1],[-1,0],[0,-1]]
const coords = p => [p.x,p.y,p.z]
const read = (bot,p) => bot.blockAt(p,false)
const placed = new WeakMap() // Tables each connected player put down in this process.

function aim(bot,p,top=false) {
  const eye = bot.entity.position.offset(0,bot.entity.eyeHeight || 1.62,0)
  const points = [p.offset(.51,top?.999:.5,.5)]
  for (const x of [.1,.5,.9]) for (const z of [.1,.5,.9]) {
    for (const y of top?[.999]:[.1,.5,.9]) points.push(p.offset(x,y,z))
  }
  return points.find(point => {
    const delta=point.minus(eye)
    const hit=delta.norm()<=4 && bot.world?.raycast(eye,delta.normalize(),4)
    return hit?.position?.equals(p) && (!top || hit.face === undefined || hit.face === 1)
  })
}
function visible(bot,p) { return !!aim(bot,p) }

// Without `from` he places it from where he is.
function site(bot,p,roomy=false,from=null) {
  const base = from ?? bot.entity.position.floored()
  const air = q => read(bot,q)?.name === 'air'
  const level = q => classify(read(bot,q.offset(0,-1,0)),'floor') === 'clear' &&
    [q,q.offset(0,1,0)].every(v => classify(read(bot,v),'feet') !== 'blocked')
  if (p.y !== base.y || Math.abs(p.x-base.x)+Math.abs(p.z-base.z) !== 1 ||
      !air(p) || classify(read(bot,p.offset(0,-1,0)),'floor') !== 'clear' || !level(base) || !is('station_floor',read(bot,p.offset(0,-1,0)))) return false
  const pos = bot.entity.position
  if (!from && Math.abs(pos.x-p.x-.5)<.85 && Math.abs(pos.z-p.z-.5)<.85) return false
  if (Object.values(bot.entities ?? {}).some(e => e !== bot.entity && e.position &&
      e.position.distanceTo(p.offset(.5,.5,.5)) < 1.4)) return false
  // Beside a private chest nothing is placed. Another chest would become one with it.
  if (dirs.some(([x,z]) => barred(bot,read(bot,p.offset(x,0,z))))) return false
  // Leave a route on both sides of the station and another exit from the player.
  const exits=dirs.filter(([x,z]) => level(base.offset(x,0,z)))
  if (level(p) && dirs.every(([x,z]) => level(p.offset(x,0,z))) && exits.length >= 3) return true
  if (roomy) return false
  // On a slope or beside a staircase, two other ways out keep the player from being boxed in.
  if (dirs.every(([x,z]) => read(bot,p.offset(x,-1,z)) && read(bot,p.offset(x,0,z))) &&
      exits.filter(([x,z]) => !base.offset(x,0,z).equals(p)).length >= 2) return true
  // A dead-end alcove can hold a table without blocking a through route.
  // Require another walkable exit and known solid walls around the alcove.
  return exits.some(([x,z])=>!base.offset(x,0,z).equals(p)) &&
    (air(p.offset(0,1,0)) || is('station_wall',read(bot,p.offset(0,1,0)))) && dirs.every(([x,z])=>{
    const q=p.offset(x,0,z)
    return q.equals(base) || is('station_wall',read(bot,q))
  })
}

// A free place for something other than the table.
function freeSpot(bot) {
  const here = bot.entity.position.floored()
  const p = [true,false].flatMap(roomy=>dirs.map(([x,z])=>here.offset(x,0,z)).filter(p=>site(bot,p,roomy)))[0]
  return p ? coords(p) : null
}

// Two chests become one when they stand side by side and face the same way, and a chest faces whoever places it.
// So: where a chest would join a single one, and where to stand for that. Nearest first.
const ways = {north:[0,-1],south:[0,1],west:[-1,0],east:[1,0]}
function joins(bot, chests) {
  const here = bot.entity.position
  return chests.flatMap(([x,y,z]) => {
    const block = read(bot,new Vec3(x,y,z)), {type,facing} = block?.name === 'chest' && block.getProperties?.() || {}
    if (type !== 'single' || !ways[facing]) return []
    const [dx,dz] = ways[facing]
    return [[dz,dx],[-dz,-dx]].map(([a,b]) => ({spot:[x+a,y,z+b],stand:[x+a+dx,y,z+b+dz],facing}))
      .filter(({spot,stand}) => read(bot,new Vec3(...spot).offset(0,1,0))?.name === 'air' && site(bot,new Vec3(...spot),false,new Vec3(...stand)))
  }).sort((a,b) => here.distanceTo(new Vec3(...a.stand))-here.distanceTo(new Vec3(...b.stand))).slice(0,8)
}
// Where a chest can stand that a second one can join later: the place, where to stand for it, and which way it has to face.
// All around him, the nearest first, but not where a pumpkin or melon would grow.
function lots(bot, reach=12) {
  const here = bot.entity.position.floored(), found = [], {kept} = require('./crops.cjs')
  const chest = q => ['chest','trapped_chest'].includes(read(bot,q)?.name)
  for (let i=-reach;i<=reach;i++) for (let j=-reach;j<=reach;j++) for (let h=-3;h<=3;h++) {
    const stand = here.offset(i,h,j)
    if (classify(read(bot,stand.offset(0,-1,0)),'floor') !== 'clear' || classify(read(bot,stand),'feet') === 'blocked') continue
    for (const [facing,[dx,dz]] of Object.entries(ways)) {
      const p = stand.offset(-dx,0,-dz) // It faces him.
      if (!site(bot,p,false,stand) || kept(bot,p) || dirs.some(([x,z]) => chest(p.offset(x,0,z)))) continue
      if ([[dz,dx],[-dz,-dx]].some(([a,b]) => {
        const q = p.offset(a,0,b)
        return read(bot,q.offset(0,1,0))?.name === 'air' && !kept(bot,q) && site(bot,q,false,stand.offset(a,0,b)) && dirs.every(([x,z]) => !chest(q.offset(x,0,z)))
      })) found.push({spot:coords(p),stand:coords(stand),facing})
    }
  }
  const far = lot => here.distanceTo(new Vec3(...lot.stand))
  return found.sort((a,b) => far(a)-far(b))
}
// Whether what he places while he looks this way will face `facing`.
function fronts(bot, point, facing) {
  const x = point.x-bot.entity.position.x, z = point.z-bot.entity.position.z, [dx,dz] = ways[facing]
  return -(x*dx+z*dz) > Math.abs(x*dz+z*dx)+.1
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
  const spot = !table && [true,false].flatMap(roomy=>dirs.map(([x,z])=>here.offset(x,0,z)).filter(p=>site(bot,p,roomy)))[0]
  return {stations:records,table:table ?? null,spot:spot ? coords(spot) : null}
}

async function place(bot,plan,signal,matches) {
  const pos = new Vec3(...plan.position), name = plan.item ?? 'crafting_table'
  if (!['crafting_table','furnace','chest'].includes(name)) throw Error('invalid-command')
  // In the closet chests stand with their backs to the wall, also on top of each other.
  const wall = plan.wall === true
  if (wall && !plan.facing) throw Error('invalid-command')
  if (plan.facing !== undefined && (name !== 'chest' || !Object.hasOwn(ways,plan.facing))) throw Error('invalid-command')
  // In a room of the mine it is the same by day and by night, and he decides himself where he keeps walking.
  const room = plan.below === true && require('./mine.cjs').below(bot)
  const check = () => {
    signal.throwIfAborted()
    if (!room && bot.time?.isDay !== true) throw Error('daylight-required')
    if (bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' ||
        !bot.entity.onGround || bot.health < plan.minimumHealth || !matches(bot,plan.before) ||
        bot.currentWindow || bot.inventory.selectedItem || !(wall ? require('./closet.cjs').berth(bot,pos,ways[plan.facing]) : room ? require('./mine.cjs').niche(bot,pos) : site(bot,pos)) || name === 'crafting_table' && stations(bot).table) {
      throw Error('placement-blocked-preconditions')
    }
  }
  check()
  const item = bot.inventory.items().find(i=>i.name===name)
  if (!item) throw Error('placement-blocked-inventory')
  await bot.equip(item,'hand')
  const faces = wall ? [[ways[plan.facing][0],0,ways[plan.facing][1]]] : [
    [0,1,0], [0,-1,0],
    [1,0,0], [-1,0,0],
    [0,0,1], [0,0,-1]
  ]
  let support = null
  let placementFace = null

  search:
  for (const [x,y,z] of faces) {
    const face = new Vec3(x,y,z)
    const reference = pos.minus(face)
    const block = read(bot,reference)

    if (!block || block.boundingBox !== 'block' ||
        !wall && !block.shapes?.some(shape =>
          shape.join(',') === '0,0,0,1,1,1')) continue

    for (const a of [.5,.1,.9]) {
      for (const b of [.5,.1,.9]) {
        const edge = n => n > 0 ? .999 : .001
        const point = reference.offset(
          x ? edge(x) : a,
          y ? edge(y) : x ? a : b,
          z ? edge(z) : b
        )

        const eye = bot.entity.position.offset(
          0,bot.entity.eyeHeight || 1.62,0)
        if (eye.distanceTo(point) > 4 || plan.facing && !fronts(bot,point,plan.facing)) continue

        signal.throwIfAborted()
        await bot.lookAt(point,true)
        check()

        const hit = bot.blockAtCursor(4)
        if (!hit?.position?.equals(reference)) continue

        const faceId = y < 0 ? 0 : y > 0 ? 1 :
          z < 0 ? 2 : z > 0 ? 3 : x < 0 ? 4 : 5

        if (hit.face !== faceId) continue

        support = reference
        placementFace = face
        break search
      }
    }
  }

  if (!support) throw Error('placement-blocked-aim')

  // Which way a chest faces, and so whether two become one, depends on where the server thinks he looks.
  if (room || plan.facing) await bot.waitForTicks(3)
  check()
  if (bot.heldItem?.name !== name) {
    throw Error('placement-blocked-cursor-held-item')
  }

  await bot.placeBlock(read(bot,support),placementFace)
  await bot._syncWindow(bot.inventory)
  if (read(bot,pos)?.name !== name || !matches(bot,plan.after) || !visible(bot,pos)) {
    throw Error('placement-unconfirmed')
  }
  if (name !== 'crafting_table') return
  placed.set(bot,(placed.get(bot) ?? new Set()).add(coords(pos).join()))
}

// Pick up a table again. Only one that this player placed, so nobody else's is ever broken.
async function reclaim(bot,plan,signal,matches) {
  const pos = new Vec3(...plan.position), key = coords(pos).join()
  const base = bot.entity.position.floored()
  const check = () => {
    signal.throwIfAborted()
    if (bot.time?.isDay !== true) throw Error('daylight-required')
    if (!placed.get(bot)?.has(key) || bot.game.dimension !== 'overworld' || bot.game.gameMode !== 'survival' ||
        !bot.entity.onGround || bot.health < plan.minimumHealth || !matches(bot,plan.before) || bot.currentWindow ||
        bot.inventory.emptySlotCount() < 1 || !bot.entity.position.floored().equals(base) || pos.y !== base.y ||
        Math.abs(pos.x-base.x)+Math.abs(pos.z-base.z) !== 1 || read(bot,pos)?.name !== 'crafting_table') throw Error('station-changed')
  }
  check()
  if (!await require('./harvest.cjs').freeHand(bot,signal)) throw Error('station-changed')
  const point = aim(bot,pos)
  if (!point) throw Error('station-changed')
  await bot.lookAt(point,true)
  check()
  if (bot.heldItem || !bot.blockAtCursor(4)?.position.equals(pos)) throw Error('station-changed')
  await bot.dig(read(bot,pos),'ignore')
  placed.get(bot).delete(key)
  for (let tick=0;tick<60 && !matches(bot,plan.after);tick++) {
    await bot.waitForTicks(1)
    signal.throwIfAborted()
  }
  if (read(bot,pos)?.name !== 'air') throw Error('block-not-removed')
  if (!matches(bot,plan.after)) throw Error('pickup-unconfirmed')
}

module.exports = {stations,freeSpot,lots,joins,place,reclaim,visible,site,aim}
