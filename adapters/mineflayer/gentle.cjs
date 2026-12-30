'use strict'
// Putting a block against a furnace or a chest opens it instead, unless he sneaks. The window then stays open and he can take nothing in hand.
const opens = /^(crafting_table|furnace|blast_furnace|smoker|chest|trapped_chest|ender_chest|barrel|anvil|chipped_anvil|damaged_anvil|loom|stonecutter|cartography_table|smithing_table|grindstone|enchanting_table|brewing_stand|beacon|hopper|dispenser|dropper|crafter|lever|note_block)$|_(shulker_box|bed|door|trapdoor|fence_gate|button|sign)$|^shulker_box$/

function gentle(bot) {
  if (bot.gentle || typeof bot.placeBlock !== 'function') return
  bot.gentle = true
  const place = bot.placeBlock
  bot.placeBlock = async (block, ...how) => {
    if (!opens.test(block?.name ?? '')) return place(block,...how)
    bot.setControlState('sneak',true)
    try {
      await bot.waitForTicks(3)
      return await place(block,...how)
    } finally { bot.setControlState('sneak',false) }
  }
}

// Whatever opened a window by mistake: the next thing he does must not suffer from it.
function shutWindow(bot) {
  if (!bot.currentWindow || typeof bot.closeWindow !== 'function') return false
  bot.closeWindow(bot.currentWindow)
  return true
}
module.exports = {gentle, shutWindow, opens}
