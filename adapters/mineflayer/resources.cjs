'use strict'
const {groundOptions} = require('./ground.cjs')
const {vision} = require('./vision.cjs')
const {survey} = require('./survey.cjs')
const {is, gatherRule} = require('./knowledge.cjs')

// Describe the surface already classified by the terrain survey. No digging or movement.
function resources(bot, sweep=false) {
  const {treeLog, pickupColumn, overhead, obstructed, remnant, inSight} = require("./wood.cjs")
  const columns = []
  const branches = []
  const map = survey(bot)
  const center = bot.entity.position.floored()
  const counts = new Map()
  const targets = []
  const logs = []
  const clues = []
  for (const [j, row] of map.rows.entries()) {
    for (const [i, symbol] of [...row].entries()) {
      const dx = i - 5
      const dz = j - 5
      const pos = center.offset(dx, 0, dz)
      // One canopy clue per column. Elevated wood takes priority over leaves.
      let clue
      for (let height = 1; height <= 6; height++) {
        const at = pos.offset(0, height, 0)
        const name = bot.blockAt(at, false)?.name
        if (is('log',{name}) || is('leaves',{name})) {
          clue = {name, position: [at.x, at.y, at.z]}
          if (is('log',{name})) break
        }
      }
      if (clue) clues.push(clue)
      if (sweep && symbol === '.' && treeLog(clue?.name)) {
        const p = pos.clone().set(...clue.position)
        if (overhead(bot,p,clue.name)) branches.push(clue)
        else if ((dx || dz) && pickupColumn(bot,p,clue.name)) columns.push(clue)
      }
      // Trunks can occupy blocked columns that have no walkable surface.
      if ((dx || dz) && '#?+'.includes(symbol)) {
        const name = bot.blockAt(pos, false)?.name
        if (is('log',{name})) {
          const log = {name, position: [pos.x, pos.y, pos.z]}
          if (treeLog(name) && bot.blockAt(pos.offset(0,1,0),false)?.name === 'air' &&
              bot.blockAt(pos.offset(0,2,0),false)?.name === name) log.gap = true
          if (treeLog(name) && bot.blockAt(pos.offset(0,2,0),false)?.name !== name) log.depleted = true
          if (sweep && treeLog(name) && !log.depleted && obstructed(bot,pos,name,log.gap)) log.obstructed=true
          if (sweep && log.depleted && remnant(bot,pos,name)) {
            delete log.depleted
            log.remnant = true
          }
          logs.push(log)
        }
      }
      if (!'.p+-'.includes(symbol)) continue
      const dy = symbol === '+' ? 0 : symbol === '-' ? -2 : -1
      const floor = bot.blockAt(center.offset(dx, dy, dz), false)
      if (!floor) continue
      counts.set(floor.name, (counts.get(floor.name) || 0) + 1)
      if (dx === 0 && dz === 0) continue
      if (symbol === '+' && gatherRule(floor.name)?.rule === 'raised') {
        targets.push({name: floor.name, position: [pos.x, pos.y, pos.z]})
      } else if (symbol === 'p' && is('surveyed_plant',bot.blockAt(pos, false))) {
        targets.push({name: bot.blockAt(pos, false).name, position: [pos.x, pos.y, pos.z]})
      }
    }
  }
  const view = vision(bot,sweep ? 64 : 24)
  // Look at each nearby trunk. Up close the sampled view covers only one block of it.
  if (sweep && view) {
    const seen = new Set(view.hits.map(h => h.position.join()))
    for (const {name,position} of logs.filter(l => treeLog(l.name))) {
      for (let height = 0; height <= 2; height++) {
        const p = center.clone().set(position[0],position[1]+height,position[2])
        const at = [p.x,p.y,p.z]
        if (!seen.has(at.join()) && bot.blockAt(p,false)?.name === name && inSight(bot,p)) view.hits.push({name,position:at})
      }
    }
  }
  const landscape = sweep ? require('./scouting.cjs').landscape(bot) : undefined
  const localLayers=[]
  for (const dy of [2,1,0,-1]) {
    const rows=[]
    for (let z=-1;z<=1;z++) {
      const row=[]
      for (let x=-1;x<=1;x++) row.push(bot.blockAt(center.offset(x,dy,z),false)?.name ?? 'unloaded')
      rows.push(row)
    }
    localLayers.push({y:center.y+dy,rows})
  }
  return {localLayers,mining: require('./mining.cjs').options(bot,map), landscape, ground: groundOptions(bot), survey: map, surfaces: Object.fromEntries(counts), targets, logs, clues, columns, overhead: branches, vision: view, daylight: bot.time?.isDay ?? null}
}
module.exports = {resources}
