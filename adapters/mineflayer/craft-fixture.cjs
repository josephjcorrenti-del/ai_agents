'use strict'
// Simulate the server separately from the adapter's inventory prediction.
function installGrid(bot,stock,save = () => {}) {
  const stack = (name,count,slot) => ({name,count,slot,type:bot.registry.itemsByName[name].id})
  const inv = bot.inventory
  inv.id = 0
  inv.selectedItem = null
  inv.slots = Array(46).fill(null)
  Object.entries(stock).forEach(([name,n],i) => { inv.slots[9+i] = stack(name,n,9+i) })
  inv.items = () => inv.slots.slice(9,45).filter(Boolean)
  inv.count = id => inv.items().filter(s => s.type === id).reduce((n,s) => n+s.count,0)
  inv.emptySlotCount = () => 36-inv.items().length
  bot.crafts = 0
  bot._syncWindow = async () => {
    const grid = inv.slots.slice(1,5).filter(Boolean)
    if (bot.crafts) {
      if (bot.rejectResult) inv.slots[9] = null
      const saved = {}
      for (const s of inv.items()) saved[s.name] = (saved[s.name] || 0) + s.count
      save(saved)
    } else if (!bot.noOutput && grid.length === 1 && grid[0].name === 'oak_log') {
      inv.slots[0] = stack('oak_planks',4,0)
    } else if (grid.length === 4 && grid.every(i => i.name === 'oak_planks')) {
      inv.slots[0] = stack('crafting_table',1,0)
    }
  }
  bot.clickWindow = async (slot,button,mode) => {
    if (slot === 0) {
      if (mode !== 1 || inv.selectedItem || !inv.slots[0]) throw Error('invalid transfer')
      const dest = inv.slots.findIndex((s,i) => i >= 9 && !s)
      inv.slots[dest] = {...inv.slots[0],slot:dest}
      inv.slots.fill(null,0,5)
      bot.crafts++
    } else if (button === 1) {
      inv.slots[slot] = stack(inv.selectedItem.name,1,slot)
      if (!--inv.selectedItem.count) inv.selectedItem = null
    } else {
      const held = inv.selectedItem
      inv.selectedItem = inv.slots[slot]
      inv.slots[slot] = held
    }
  }
}
module.exports = {installGrid}
