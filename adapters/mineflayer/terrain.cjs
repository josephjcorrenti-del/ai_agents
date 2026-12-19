'use strict'

// Only for the pinned vanilla 1.21.1 adapter. Shape alone misses harmful blocks.
const clear = new Set(['air', 'cave_air'])
const hazardousPlants = new Set(['sweet_berry_bush', 'wither_rose'])
const excluded = new Set(['magma_block', 'blue_ice', 'packed_ice', 'ice', 'frosted_ice',
  'redstone_ore', 'deepslate_redstone_ore', 'suspicious_sand', 'suspicious_gravel',
  'soul_sand', 'slime_block', 'honey_block', 'powder_snow', 'tnt'])
const fullCube = [0, 0, 0, 1, 1, 1]

function supportsWalking(block) {
  if (!block || excluded.has(block.name) || block.transparent !== false ||
      block.boundingBox !== 'block' || block.shapes?.length !== 1) return false
  const shape = block.shapes[0]
  if (shape.length !== 6 || !fullCube.every((v, i) => shape[i] === v)) return false
  // Reject mechanisms and unrecognized states, including waterlogging.
  const props = block.getProperties?.()
  if (!props || Object.keys(props).some(key => key !== 'snowy' && !(key === 'axis' && block.name === 'deepslate'))) return false
  return ['mineable/shovel', 'mineable/pickaxe', 'mineable/axe'].includes(block.material)
}

function canProbe(block) {
  return block?.material?.split(';').includes('plant') &&
    !hazardousPlants.has(block.name) &&
    block.boundingBox === 'empty' && block.shapes?.length === 0 &&
    String(block.getProperties?.().waterlogged) !== 'true'
}

function classify(block, layer) {
  if (layer === 'floor') return supportsWalking(block) ? 'clear' : 'blocked'
  if (clear.has(block?.name)) return 'clear'
  return canProbe(block) ? 'trial' : 'blocked'
}
module.exports = {classify}
