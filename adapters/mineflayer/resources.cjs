'use strict'
const {survey} = require('./survey.cjs')

// Describe the surface already classified by the terrain survey. No digging or movement.
function resources(bot) {
  const map = survey(bot)
  const center = bot.entity.position.floored()
  const counts = new Map()
  const targets = []
  for (const [j, row] of map.rows.entries()) {
    for (const [i, symbol] of [...row].entries()) {
      if (!'.p+-'.includes(symbol)) continue
      const dx = i - 5
      const dz = j - 5
      const dy = symbol === '+' ? 0 : symbol === '-' ? -2 : -1
      const floor = bot.blockAt(center.offset(dx, dy, dz), false)
      if (!floor) continue
      counts.set(floor.name, (counts.get(floor.name) || 0) + 1)
      if (dx === 0 && dz === 0) continue
      const pos = center.offset(dx, 0, dz)
      if (symbol === '+' && floor.name === 'red_sand') {
        targets.push({name: floor.name, position: [pos.x, pos.y, pos.z]})
      } else if (symbol === 'p' && bot.blockAt(pos, false)?.name === 'dead_bush') {
        targets.push({name: 'dead_bush', position: [pos.x, pos.y, pos.z]})
      }
    }
  }
  return {survey: map, surfaces: Object.fromEntries(counts), targets}
}
module.exports = {resources}
