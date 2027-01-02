'use strict'

// He may try whatever has the right shape. Knowledge names only what does harm.
const {is} = require('./knowledge.cjs')
const fullCube = [0, 0, 0, 1, 1, 1]

const dry = block => String(block.getProperties?.()?.waterlogged) !== 'true'

// Any whole block will do that is not known to do harm. Leaves are cut, not climbed.
function supportsWalking(block) {
  if (!block || is('unsafe_floor',block) || is('hazard',block) || is('leaves',block) || block.boundingBox !== 'block' ||
      block.shapes?.length !== 1 || !dry(block)) return false
  const shape = block.shapes[0]
  return shape.length === 6 && fullCube.every((v, i) => shape[i] === v)
}

// Anything without a body can be walked through, such as plants, torches and rails. A single layer of snow has none either.
function canProbe(block) {
  return !!block && block.boundingBox === 'empty' && block.shapes?.length === 0 && dry(block) &&
    !['hazard','hazardous_plant','impassable'].some(group => is(group,block))
}

function classify(block, layer) {
  if (layer === 'floor') return supportsWalking(block) ? 'clear' : 'blocked'
  if (is('open',block)) return 'clear'
  return canProbe(block) ? 'trial' : 'blocked'
}
// Farmland and paths are a sixteenth lower than a full block. Feet on them belong to the block above.
const sunken = block => is('sunken',block) && block.boundingBox === 'block'
const stand = bot => bot.entity.position.offset(0,.07,0).floored()
// The worlds he knows how to walk in.
const known = bot => ['overworld','the_nether'].includes(bot.game?.dimension)
module.exports = {known, classify, sunken, stand}
