'use strict'
// The recipes the server itself announces at sign-in, also those a data pack or a server mod adds.
const kinds = {'minecraft:crafting_shaped':'shaped','minecraft:crafting_shapeless':'loose','minecraft:smelting':'smelted','minecraft:smithing_transform':'smithed'}
const page = 600 // Recipes in one report, so that a line stays short enough to send.

// The packet library still counts a kind of recipe the game dropped long ago, so every later one has the wrong number
// and the whole list is unreadable. Has to run before the connection is made. Does nothing once the library is right.
function mend(version) {
  // Ore and obsidian that need a better pickaxe lack the speed of pickaxes there. Obsidian would take 75 seconds instead of 9.4.
  const materials = require('minecraft-data')(version)?.materials ?? {}
  for (const name of Object.keys(materials)) if (/^incorrect_for_/.test(name)) materials[name] = materials['mineable/pickaxe']
  const kind = require('minecraft-data')(version)?.protocol?.play?.toClient?.types?.packet_declare_recipes?.[1]?.[0]?.type?.[1]?.type?.[1]
    ?.find(field => field.name === 'type')?.type?.[1]
  const names = Object.values(kind?.mappings ?? {})
  if (names.includes('minecraft:crafting_special_banneraddpattern')) {
    kind.mappings = Object.fromEntries(names.filter(name => name !== 'minecraft:crafting_special_banneraddpattern').map((name,i) => [i,name]))
  }
}

// Names instead of numbers. A recipe with anything this game version does not have is left out and counted.
function read(registry, packet) {
  const recipes = [], result = {recipes,strange:0,complete:true}
  const named = slot => registry.items[slot?.itemId]?.name
  for (const {name,type,data} of packet?.recipes ?? []) {
    if (typeof type !== 'string') { // A kind of recipe from a mod. What follows it cannot be read.
      result.strange++
      result.complete = false
      break
    }
    const kind = kinds[type]
    if (!kind || !data?.result) continue
    const cells = (kind === 'shaped' ? data.ingredients.flat() : kind === 'loose' ? data.ingredients :
      kind === 'smelted' ? [data.ingredient] : [data.template,data.base,data.addition]).map(options => options.map(named))
    const makes = named(data.result)
    // An item with its own data only looks like the ordinary one.
    if (!makes || data.result.addedComponentCount || cells.some(options => options.length && !options.every(Boolean))) { result.strange++; continue }
    recipes.push({kind,makes,made:data.result.itemCount,width:kind === 'shaped' ? data.gridWidth : 0,cells,own:String(name).startsWith('minecraft:')})
  }
  return result
}

function cookbook(bot) {
  let book = null
  bot._client?.on('declare_recipes',packet => { try { book = read(bot.registry,packet) } catch { book = null } })
  bot.cookbook = {
    report(start=0) {
      if (!Number.isSafeInteger(start) || start < 0) throw Error('invalid-command')
      if (!book) return {total:0,strange:0,complete:false,sets:[],recipes:[]}
      // Many recipes share a long list of choices, such as every kind of planks.
      const sets = [], index = new Map()
      const recipes = book.recipes.slice(start,start+page).map(({cells,...rest}) => ({...rest,cells:cells.map(options => {
        const key = options.join()
        if (!index.has(key)) { index.set(key,sets.length); sets.push(options) }
        return index.get(key)
      })}))
      return {total:book.recipes.length,strange:book.strange,complete:book.complete,sets,recipes}
    },
    // The recipe that turns exactly the spent items into the product, with one item named for each cell of the grid.
    find(product, made, spent) {
      for (const {kind,makes,made:n,width,cells} of book?.recipes ?? []) {
        if (makes !== product || n !== made || !['shaped','loose'].includes(kind)) continue
        const placed = fill(cells,spent)
        if (!placed) continue
        const height = width ? cells.length/width : 0, table = width ? width > 2 || height > 2 : cells.length > 4
        return {table,grid(size) {
          const grid = Array(size*size).fill(null)
          placed.forEach((name,i) => { if (name) grid[width ? Math.floor(i/width)*size+i%width : i] = name })
          return grid
        }}
      }
      return null
    }
  }
}

// Choose one item for every cell so that all of `spent` is used and nothing else.
function fill(cells, spent) {
  const left = new Map(Object.entries(spent)), chosen = []
  if (cells.filter(options => options.length).length !== [...left.values()].reduce((a,b) => a+b,0)) return null
  const place = i => {
    if (i === cells.length) return true
    if (!cells[i].length) { chosen[i] = null; return place(i+1) }
    for (const [name,n] of left) {
      if (!n || !cells[i].includes(name)) continue
      left.set(name,n-1); chosen[i] = name
      if (place(i+1)) return true
      left.set(name,n)
    }
    return false
  }
  return place(0) ? chosen : null
}
module.exports = {cookbook, mend, read, fill}
