'use strict'

// Shape alone misses harmful blocks. Knowledge names those, geometry rules stay here.
const {is} = require('./knowledge.cjs')
const fullCube = [0, 0, 0, 1, 1, 1]

function supportsWalking(block) {
  if (!block || is('unsafe_floor',block) || is('hazard',block) || block.transparent !== false ||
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
    !is('hazardous_plant',block) &&
    block.boundingBox === 'empty' && block.shapes?.length === 0 &&
    String(block.getProperties?.().waterlogged) !== 'true'
}

function classify(block, layer) {
  if (layer === 'floor') return supportsWalking(block) ? 'clear' : 'blocked'
  if (is('open',block)) return 'clear'
  return canProbe(block) ? 'trial' : 'blocked'
}
module.exports = {classify}
