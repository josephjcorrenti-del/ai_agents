'use strict'
const {inSight} = require('./wood.cjs')

// Check after every reconnect, before any control input.
async function checkApproach(bot, plan) {
  const here = bot.entity.position.floored()
  const expected = plan.start || plan.stand
  if (bot.game.dimension !== 'overworld' || !bot.entity.onGround ||
      (expected && !here.equals(here.clone().set(...expected)))) throw Error('start-mismatch')
  if (plan.daylightOnly && bot.time?.isDay !== true) throw Error('daylight-required')
  if (bot.health < plan.minimumHealth) throw Error('health-dropped')
  const target = here.clone().set(...plan.logPosition)
  if (bot.blockAt(target, false)?.name !== plan.logName) throw Error('log-changed')
  if (!plan.stand) return
  if (Math.abs(target.x-here.x) + Math.abs(target.z-here.z) !== 1 ||
      Math.abs(target.y-here.y) > 1) throw Error('start-mismatch')
  await bot.lookAt(target.offset(0.51, 0.5, 0.5), true)
  const hit = bot.blockAtCursor(4)
  // Up close the block above hides this one's center, though its near face is in view.
  if (!hit?.position?.equals(target) && !inSight(bot,target)) throw Error('no-sight')
}
module.exports = {checkApproach}
