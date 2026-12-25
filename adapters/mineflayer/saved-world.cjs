'use strict'
// Read blocks from a copy of a saved world, for the simulator. Never point this at a world a server is using.
const fs = require('node:fs')
const path = require('node:path')
const zlib = require('node:zlib')
const nbt = require('prismarine-nbt')
const data = require('minecraft-data')('1.21.1')
const Block = require('prismarine-block')('1.21.1')

function savedWorld(folder) {
  const files = new Map(), chunks = new Map(), states = new Map()
  const state = entry => {
    const id = JSON.stringify(entry)
    if (!states.has(id)) {
      const name = entry.Name.replace('minecraft:',''), values = {}
      for (const [key,value] of Object.entries(entry.Properties ?? {})) values[key] = value === 'true' ? true : value === 'false' ? false : /^\d+$/.test(value) ? +value : value
      states.set(id,entry.Properties ? Block.fromProperties(name,values,0).stateId : data.blocksByName[name].defaultState)
    }
    return states.get(id)
  }
  const load = (cx,cz) => {
    const region = (cx >> 5)+'.'+(cz >> 5), file = path.join(folder,`r.${region}.mca`)
    if (!files.has(region)) files.set(region,fs.existsSync(file) ? fs.readFileSync(file) : null)
    const all = files.get(region), at = ((cx & 31)+(cz & 31)*32)*4, from = all?.length ? all.readUIntBE(at,3)*4096 : 0
    if (!from) return null
    const root = nbt.simplify(nbt.parseUncompressed(zlib.inflateSync(all.subarray(from+5,from+4+all.readUInt32BE(from))),'big'))
    if (root.Status !== 'minecraft:full') return null
    const sections = new Map()
    for (const {Y,block_states:blocks} of root.sections) {
      if (blocks) sections.set(Y,{palette:blocks.palette.map(state),data:blocks.data,bits:Math.max(4,Math.ceil(Math.log2(blocks.palette.length)))})
    }
    return sections
  }
  // The state of a block, or null where the world was never generated.
  return (x,y,z) => {
    const cx = x >> 4, cz = z >> 4, key = cx+','+cz
    if (!chunks.has(key)) chunks.set(key,load(cx,cz))
    const sections = chunks.get(key), section = sections?.get(y >> 4)
    if (!sections) return null
    if (!section) return data.blocksByName.air.defaultState
    if (!section.data) return section.palette[0]
    const n = (y & 15)*256+(z & 15)*16+(x & 15), each = Math.floor(64/section.bits), [high,low] = section.data[Math.floor(n/each)]
    const shift = (n%each)*section.bits, mask = 2**section.bits-1
    const value = shift >= 32 ? high >>> (shift-32) : shift ? (low >>> shift) | (high << (32-shift)) : low
    return section.palette[value & mask]
  }
}
module.exports = {savedWorld}
