'use strict'
const {RaycastIterator} = require('prismarine-world').iterators
const radians = Math.PI / 180
const range = 24

// Sample a level fan centered on the player's heading, including the canopy.
function vision(bot) {
  const {position, yaw, eyeHeight} = bot.entity
  if (!Number.isFinite(yaw)) return null
  const eye = position.offset(0, eyeHeight || 1.62, 0)
  const cells = new Map()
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
        const key = [x, y, z].join()
        if (!cells.has(key)) cells.set(key, bot.blockAt(eye.clone().set(x, y, z), false))
        const block = cells.get(key)
        if (!block) {
          incomplete = true
          break
        }
        const name = block.name
        if (name.endsWith('_leaves') || name.endsWith('_log')) {
          hits.set(key, {name, position: [x, y, z]})
          break
        }
        if (block.boundingBox === 'block' || block.shapes?.length) break
      }
    }
  }
  const distance = hit => eye.distanceTo(eye.clone().set(...hit.position).offset(0.5, 0.5, 0.5))
  const sorted = [...hits.values()].sort((a, b) => distance(a) - distance(b))
  const nearest = suffix => sorted.filter(hit => hit.name.endsWith(suffix)).slice(0, 8)
  return {bearing: (Math.round(-yaw / radians) % 360 + 360) % 360, range, incomplete,
    hits: [...nearest('_log'), ...nearest('_leaves')]}
}

module.exports = {vision}
