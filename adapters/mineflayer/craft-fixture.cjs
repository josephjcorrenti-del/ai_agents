'use strict'
// Simulate the server separately from the adapter's inventory prediction.
function installGrid(bot,stock,save = () => {}) {
  const stack = (name,count,slot) => ({name,count,slot,type:bot.registry.itemsByName[name].id})
  const inv = bot.inventory
  inv.id = 0
  inv.selectedItem = null
  inv.slots = Array(46).fill(null)
  Object.entries(stock).forEach(([name,n],i) => { inv.slots[10+i] = stack(name,n,10+i) })
  inv.items = () => inv.slots.slice(10,46).filter(Boolean)
  inv.count = id => inv.items().filter(s => s.type === id).reduce((n,s) => n+s.count,0)
  inv.emptySlotCount = () => 36-inv.items().length
  bot.openBlock = async block => {
    if (block.name !== 'crafting_table') throw Error('wrong table')
    inv.type = 'minecraft:crafting'
    inv.inventoryStart = 10
    bot.currentWindow = inv
    return inv
  }
  bot.closeWindow = () => { bot.currentWindow = null }
  bot.crafts = 0
  bot._syncWindow = async () => {
    const grid = inv.slots.slice(1,bot.currentWindow ? 10 : 5).filter(Boolean) // Armour lies behind the small grid.
    if (bot.crafts) {
      if (bot.rejectResult) inv.slots[10] = null
      const saved = {}
      for (const s of inv.items()) saved[s.name] = (saved[s.name] || 0) + s.count
      save(saved)
    } else if (bot.currentWindow && grid.length === 5 &&
        ['oak_planks','cobblestone'].some(n=>[1,2,3].every(i=>inv.slots[i]?.name===n)) &&
        [5,8].every(i=>inv.slots[i]?.name==='stick')) {
      inv.slots[0] = stack(inv.slots[1].name==='cobblestone'?'stone_pickaxe':'wooden_pickaxe',1,0)
    } else if (!bot.currentWindow && grid.length === 2 &&
        [1,3].every(i=>inv.slots[i]?.name==='oak_planks')) {
      inv.slots[0] = stack('stick',4,0)
    } else if (!bot.noOutput && grid.length === 1 && grid[0].name === 'oak_log') {
      inv.slots[0] = stack('oak_planks',4,0)
    } else if (grid.length === 4 && grid.every(i => i.name === 'oak_planks')) {
      inv.slots[0] = stack('crafting_table',1,0)
    } else if (!bot.noOutput && grid.length) {
      // Any other recipe, matched against the game's own registry.
      const width = bot.currentWindow ? 3 : 2, cells = [0,1,2].slice(0,width)
      const same = r => r.inShape.length <= width && r.inShape.every(row => row.length <= width) && cells.every(y => cells.every(x => {
        const id = r.inShape[y]?.[x]
        return (inv.slots[y*width+x+1]?.type ?? null) === (id ?? null)
      }))
      for (const [id,recipes] of Object.entries(bot.registry.recipes)) {
        const loose = r => r.ingredients.length === grid.length && [...r.ingredients].sort().join() === grid.map(i => i.type).sort().join()
        const r = recipes.find(r => r.inShape ? same(r) : loose(r))
        if (r) inv.slots[0] = stack(bot.registry.items[id].name,r.result.count,0)
      }
      // Then the server's own.
      const at = i => inv.slots[i+1]?.name
      for (const {width:w,cells:own,makes,made=1} of bot.served ?? []) {
        const spots = w ? own.map((_,i) => Math.floor(i/w)*width+i%w) : own.map((_,i) => i)
        if (spots.length && own.filter(o => o.length).length === grid.length && own.every((o,i) => o.length ? o.includes(at(spots[i])) : !at(spots[i]))) inv.slots[0] = stack(makes,made,0)
      }
    }
  }
  bot.clickWindow = async (slot,button,mode) => {
    if (slot === 0) {
      if (mode !== 1 || inv.selectedItem || !inv.slots[0]) throw Error('invalid transfer')
      const dest = inv.slots.findIndex((s,i) => i >= 10 && !s)
      inv.slots[dest] = {...inv.slots[0],slot:dest}
      inv.slots.fill(null,0,bot.currentWindow ? 10 : 5)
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
