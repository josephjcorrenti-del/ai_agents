'use strict'
const {clear, scoutTolerance} = require('./elevation.cjs')

// Read the negotiated numeric order even when block.biome has no name.
const registries = new WeakMap()
function trackBiomes(bot) {
  bot._client?.on?.('registry_data', packet => {
    if (packet.id === 'minecraft:worldgen/biome' && Array.isArray(packet.entries)) {
      registries.set(bot,packet.entries.map(entry => entry.key))
    }
  })
}
function biomeAt(bot,p) {
  const block = bot.blockAt(p,false)
  if (!block) return null
  const id = bot.world?.getBiome?.(p) ?? block.biome?.id
  const names = registries.get(bot)
  const name = names && Number.isInteger(id) ? names[id] : block.biome?.name
  return typeof name === 'string' && /^(minecraft:)?[a-z0-9_]+$/.test(name)
    ? name.replace(/^minecraft:/,'') : null
}

// Biome samples are navigation hints from loaded chunks, never permission to move.
function landscape(bot) {
  const pos = bot.entity.position
  const center = pos.floored()
  const biome = p => biomeAt(bot,p)
  const samples = []
  for (let i=0;i<8;i++) for (const radius of [8,20,36,56]) {
    const a = i*Math.PI/4
    const p = center.offset(Math.round(Math.sin(a)*radius),0,-Math.round(Math.cos(a)*radius))
    const name = biome(p)
    if (name) samples.push({name,x:p.x,z:p.z})
  }
  const ledges = []
  if (bot.entity.onGround && pos.distanceTo(center.offset(.5,0,.5)) <= scoutTolerance) {
    for (const [dx,dz] of [[1,0],[-1,0],[0,1],[0,-1]]) for (const dy of [1,-1]) {
      const to = center.offset(dx,dy,dz)
      // Both directions need jump clearance, even for a descent.
      if (dy===1 ? clear(bot,center,to,true) : clear(bot,to,center,true)) {
        ledges.push([to.x,to.y,to.z])
      }
    }
  }
  return {biome:biome(center), samples, ledges}
}
module.exports = {landscape, trackBiomes}
