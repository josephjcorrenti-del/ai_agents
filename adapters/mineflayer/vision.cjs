'use strict'
const {RaycastIterator} = require('prismarine-world').iterators
const radians = Math.PI / 180


// Sample a level fan centered on the player's heading, including the canopy.
function vision(bot, range=24) {
  const {position, yaw, eyeHeight} = bot.entity
  if (!Number.isFinite(yaw)) return null
  const eye = position.offset(0, eyeHeight || 1.62, 0)
  // A ray stays within range of this eye. Cache only the visibility decision.
  const cells = new Map()
  const origin = eye.floored()
  const stride = Math.ceil(range)*2+3
  const hits = new Map()
  let incomplete = false
  for (let angle = -45; angle <= 45; angle += 1.5) {
    const heading = yaw + angle * radians
    for (let elevation = -30; elevation <= 30; elevation += 2) {
      const pitch = elevation * radians
      const dir = eye.clone().set(-Math.sin(heading) * Math.cos(pitch),
        Math.sin(pitch), -Math.cos(heading) * Math.cos(pitch))
      const ray = new RaycastIterator(eye, dir, range)
      for (let cell = ray.next(); cell; cell = ray.next()) {
        const {x, y, z} = cell
        const key = ((x-origin.x)*stride + y-origin.y)*stride + z-origin.z
        let state = cells.get(key)
        if (state === undefined) {
          const block = bot.blockAt(eye.clone().set(x,y,z),false)
          if (!block) state = -1
          else if (block.name.endsWith('_leaves') || block.name.endsWith('_log')) {
            hits.set(key,{name:block.name,position:[x,y,z]})
            state = 1
          } else state = block.boundingBox === 'block' || block.shapes?.length ? 1 : 0
          cells.set(key,state)
        }
        if (state === -1) incomplete = true
        if (state !== 0) break
      }
    }
  }
  const distance = hit => eye.distanceTo(eye.clone().set(...hit.position).offset(0.5, 0.5, 0.5))
  const sorted = [...hits.values()].sort((a, b) => distance(a) - distance(b))
  const nearest = suffix => sorted.filter(hit => hit.name.endsWith(suffix)).slice(0, 8)
  // Keep distant evidence even when near leaves occupy every nearest slot.
  const selected = [...nearest('_log'), ...nearest('_leaves')]
  if (range > 24) {
    const votes = new Map()
    for (const hit of sorted) {
      const [x,,z] = hit.position
      const key = [Math.floor(x/8),Math.floor(z/8),hit.name.endsWith('_log')].join()
      const used = votes.get(key) || 0
      if (used < 5 && !selected.includes(hit)) selected.push(hit)
      votes.set(key,used+1)
      if (selected.length >= 96) break
    }
  }
  return {bearing: (Math.round(-yaw / radians) % 360 + 360) % 360, range, incomplete,
    hits: selected}
}

module.exports = {vision}
