'use strict'
const {classify} = require('./terrain.cjs')

const hazards = new Set(['lava', 'fire', 'soul_fire', 'magma_block', 'cactus',
  'sweet_berry_bush', 'wither_rose', 'powder_snow', 'campfire', 'soul_campfire'])
const solid = block => classify(block, 'floor') === 'clear'
const air = block => classify(block, 'feet') === 'clear'

// Heights are relative to the starting feet. A rise describes geometry only.
function column(read) {
  const feet = read(0)
  const head = read(1)
  if (!feet || !head) return '?'
  const raised = solid(feet)
  const surface = raised ? feet : read(-1)
  const upper = raised ? read(2) : head
  const relevant = [surface, feet, head, upper]
  if (relevant.some(b => hazards.has(b?.name))) return '!'
  if (relevant.some(b => b?.name === 'water' || String(b?.getProperties?.()?.waterlogged) === 'true')) return '~'
  if (!surface || !upper) return '?'
  if (raised) return air(head) && air(upper) ? '+' : '#'
  if (solid(head)) return '#'
  if (air(surface)) {
    if (!air(feet) || !air(head)) return '?'
    const below = read(-2)
    if (!below) return '?'
    if (hazards.has(below.name)) return '!'
    if (below.name === 'water') return '~'
    if (solid(below)) return '-'
    return air(below) ? 'v' : '?'
  }
  if (!solid(surface)) return '?'
  const clearance = [classify(feet, 'feet'), classify(head, 'head')]
  if (clearance.includes('blocked')) return '?'
  return clearance.includes('trial') ? 'p' : '.'
}

function survey(bot) {
  const center = bot.entity.position.floored()
  const rows = []
  for (let z = -5; z <= 5; z++) {
    let row = ''
    for (let x = -5; x <= 5; x++) {
      row += column(y => bot.blockAt(center.offset(x, y, z), false))
    }
    rows.push(row)
  }
  return {center: [center.x, center.y, center.z], rows}
}

function chunkSurvey(bot) {
  const center=bot.entity.position.floored()
  const x=Math.floor(center.x/16)*16, z=Math.floor(center.z/16)*16
  const rows=[]
  for(let j=0;j<16;j++) {
    let row=''
    for(let i=0;i<16;i++) row+=column(y=>bot.blockAt(center.offset(x+i-center.x,y,z+j-center.z),false))
    rows.push(row)
  }
  return {origin:[x,center.y,z],rows}
}
module.exports = {survey, column, chunkSurvey}
