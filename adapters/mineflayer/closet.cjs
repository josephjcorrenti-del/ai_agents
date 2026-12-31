'use strict'
// The closet: a closed room for the chests at home. Its sign hangs at the door.
const {Vec3} = require('vec3')
const {classify} = require('./terrain.cjs')
const {is} = require('./knowledge.cjs')
const dirs = [[1,0],[-1,0],[0,1],[0,-1]], near = 3, largest = 400
const read = (bot,p) => bot.blockAt(p,false)
const door = block => /_door$/.test(block?.name ?? '')
const holds = block => ['chest','trapped_chest'].includes(block?.name)

// The room behind the door nearest to the sign: its floor as [x,z], the height for his feet, how many blocks are free above that, and the door.
// Places with a chest count as floor. Null when there is no door, when part of it is not loaded, or when nothing closes it.
function measure(bot, sign) {
  const at = new Vec3(...sign), doors = []
  for (let x=-near;x<=near;x++) for (let z=-near;z<=near;z++) for (let y=-near;y<=1;y++) {
    const p = at.offset(x,y,z)
    if (door(read(bot,p)) && !door(read(bot,p.offset(0,-1,0)))) doors.push(p)
  }
  doors.sort((a,b) => a.distanceTo(at)-b.distanceTo(at))
  const open = p => {
    const feet = read(bot,p), head = read(bot,p.offset(0,1,0)), floor = read(bot,p.offset(0,-1,0))
    if (!feet || !head || !floor) return null
    if (door(feet)) return false
    if (holds(feet)) return true
    return classify(floor,'floor') === 'clear' && classify(feet,'feet') !== 'blocked' && classify(head,'feet') !== 'blocked'
  }
  for (const entry of doors) {
    const rooms = []
    for (const [dx,dz] of dirs) {
      const start = entry.offset(dx,0,dz)
      if (!open(start)) continue
      const seen = new Map([[start.toString(),start]]), queue = [start]
      let closed = true
      while (closed && queue.length) {
        const p = queue.shift()
        for (const [x,z] of dirs) {
          const q = p.offset(x,0,z), free = open(q)
          if (free === null) { closed = false; break }
          // Without a wall there it is a step or the open country, not a room.
          if (free === false && !door(read(bot,q)) && classify(read(bot,q),'feet') !== 'blocked') { closed = false; break }
          if (!free || seen.has(q.toString())) continue
          seen.set(q.toString(),q)
          queue.push(q)
          if (seen.size > largest) { closed = false; break }
        }
      }
      if (closed) rooms.push([...seen.values()])
    }
    if (!rooms.length) continue
    const cells = rooms.sort((a,b) => b.length-a.length)[0]
    let high = 0
    while (high < 6 && cells.every(p => { const b = read(bot,p.offset(0,high,0)); return b && (is('open',b) || holds(b) || /_sign$|torch$|lantern$/.test(b.name)) })) high++
    return {floor:cells.map(p => [p.x,p.z]),y:entry.y,high,door:[entry.x,entry.z]}
  }
  return null
}

// Whether a chest can go here with its back to the wall: on the floor or on another chest, and with room to stand and open it.
function berth(bot, p, [dx,dz]) {
  const below = read(bot,p.offset(0,-1,0)), above = read(bot,p.offset(0,1,0)), back = read(bot,p.offset(-dx,0,-dz)), here = bot.entity.position.floored()
  if (read(bot,p)?.name !== 'air' || !back || back.boundingBox !== 'block' || holds(back)) return false
  if (!holds(below) && classify(below,'floor') !== 'clear') return false
  if (!above || above.boundingBox === 'block' && !holds(above) && above.transparent !== true) return false
  return here.x === p.x+dx && here.z === p.z+dz && p.y >= here.y && p.y <= here.y+2
}
module.exports = {measure,berth}
