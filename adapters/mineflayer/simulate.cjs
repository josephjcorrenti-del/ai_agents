// Exercise the actual bridge without invoking Microsoft or contacting a server.
const fs = require('node:fs')
const {EventEmitter} = require('node:events')
const {Vec3} = require('vec3')
const {session} = require('./bridge.cjs')
const streaming = process.argv[3] === '--scout'
const request = streaming ? {action:'navigate'} : JSON.parse(fs.readFileSync(0,'utf8'))
// Task tests share a fixture position across separate simulated connections.
const saved = require('node:path').join(process.argv[2], 'simulated-position.json')
function createBot(options) {
  const bot = new EventEmitter()
  let held = false, ticking = false, waiting = 0
  const run = () => {
    if (ticking) return
    ticking = true
    let still = 0
    const tick = () => {
      // As in the game: a push for every tick the key is held, and friction.
      const {position,velocity,yaw} = bot.entity
      if (held) { velocity.x -= Math.sin(yaw)*.098; velocity.z -= Math.cos(yaw)*.098 }
      if (Math.hypot(velocity.x,velocity.z) < .003) velocity.set(0,0,0)
      position.x += velocity.x; position.z += velocity.z
      velocity.x *= .546; velocity.z *= .546
      bot.emit('physicsTick')
      still = held || velocity.x || velocity.z ? 0 : still+1
      if (still > 40 && !waiting) ticking = false // Whoever waits for the clock would wait forever.
      else setImmediate(tick)
    }
    setImmediate(tick)
  }
  Object.assign(bot, {
    game: {dimension:'overworld'}, username: options.username, health: 20, food: 19,
    entity: {position: new Vec3(0.5, 64, 0.5), velocity: new Vec3(0,0,0), onGround: true, yaw:0},
    inventory: {items: () => []},
    waitForTicks: n => ticking ? new Promise(done => { waiting++; const on = () => { if (!--n) { waiting--; bot.off('physicsTick',on); done() } }; bot.on('physicsTick',on) }) : Promise.resolve(), waitForChunksToLoad: async () => {},
    quit: () => bot.emit('end'), clearControlStates: () => { held = false },
    blockAt: p => p.y < 64 || (request.obstacle && p.x === 0 && p.z === -1 && p.y === 64) ? {
      name: 'stone', material: 'mineable/pickaxe', transparent: false,
      shapes: [[0,0,0,1,1,1]], boundingBox: 'block', getProperties: () => ({})
    } : {name: 'air'},
    look: async yaw => { bot.entity.yaw = yaw },
    // The keys only count. A clock of its own does the walking.
    setControlState(key, on) {
      if (key === 'forward') held = on
      if (on) run()
    }
  })
  if (streaming) bot.time = {isDay:true}
  if (request.craftTrial || request.pickTrial) {
    const file = saved + '.stock'
    const stock = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file,'utf8')) : request.mineTrial ? {wooden_pickaxe:1,stick:2,oak_planks:3,crafting_table:1} : request.pickTrial ? {oak_log:2,sand:1,crafting_table:2} : {oak_log:1,sand:1,crafting_table:1}
    bot.registry = require('minecraft-data')('1.21.1')
    bot.game.gameMode = 'survival'
    bot.time = {isDay:true}
    require('./craft-fixture.cjs').installGrid(bot,stock, items => {
      fs.writeFileSync(file,JSON.stringify(items))
    })
    require('mineflayer/lib/plugins/craft')(bot)
  }
  if (request.pickTrial) {
    const site = saved + '.table'
    const read = bot.blockAt
    let table = fs.existsSync(site) ? new Vec3(...JSON.parse(fs.readFileSync(site))) : null
    bot.blockAt = p => ({...read(p), position:p, name:table?.equals(p) ? 'crafting_table' : read(p).name})
        bot.world = {
      raycast: (origin, direction, range) => {
        for (let d = 0; d <= range; d += 0.025) {
          const p = origin.plus(direction.scaled(d)).floored()
          const block = bot.blockAt(p)
          if (block && block.name !== 'air') return block
        }
        return null
      }
    }
    bot.equip = async item => { bot.heldItem = item }
    bot.lookAt = async p => {
      bot.aim = p.floored()
      bot.aimPoint = p
    }
    bot.blockAtCursor = () => {
      const eye = bot.entity.position.offset(
        0,bot.entity.eyeHeight || 1.62,0)
      const direction = bot.aimPoint.minus(eye).normalize()
      let previous = eye.floored()

      for (let d = 0; d <= 4; d += .001) {
        const p = eye.plus(direction.scaled(d)).floored()
        const block = bot.blockAt(p)
        if (block && block.name !== 'air') {
          const normal = previous.minus(p)
          const face = normal.y < 0 ? 0 : normal.y > 0 ? 1 :
            normal.z < 0 ? 2 : normal.z > 0 ? 3 :
            normal.x < 0 ? 4 : normal.x > 0 ? 5 : undefined
          return {...block,face}
        }
        previous = p
      }
      return null
    }
    bot.placeBlock = async (block, face) => {
      table = block.position.plus(face)
      fs.writeFileSync(site,JSON.stringify([table.x,table.y,table.z]),{flag:'wx'})
      bot.heldItem.count--
      bot.crafts++
    }
  }
  if (request.mineTrial) {
    const file = saved + '.cuts'
    const cuts = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file)) : []
    const read = bot.blockAt
    const pick = bot.inventory.items().find(i=>i.name==='wooden_pickaxe')
    Object.assign(pick,{maxDurability:59,durabilityUsed:cuts.length,enchants:[]})
    const faces = ['-1,64,0','0,64,-1','0,64,1']
    const key = p=>[p.x,p.y,p.z].join()
    const table = new Vec3(1,64,0)
    bot.blockAt = p=>{
      if (p.equals(table)) return {...read(p),name:'crafting_table',position:p}
      if (faces.includes(key(p)) && !cuts.includes(key(p))) {
        return {...read(p.offset(0,-1,0)),position:p,canHarvest:id=>id===pick.type}
      }
      return read(p)
    }
    bot.world={raycast:()=>bot.blockAt(table)}
    bot.blockAtCursor=()=>bot.blockAt(bot.aim)
    bot.canDigBlock=()=>true
    bot.dig=async block=>{
      if (bot.heldItem!==pick || !faces.includes(key(block.position)) ||
          cuts.includes(key(block.position))) throw Error('wrong dig')
      cuts.push(key(block.position))
      pick.durabilityUsed++
      const inv=bot.inventory
      const cobble=inv.items().find(i=>i.name==='cobblestone')
      if (cobble) cobble.count++
      else inv.slots[20]={slot:20,name:'cobblestone',count:1,type:bot.registry.itemsByName.cobblestone.id}
      fs.writeFileSync(file,JSON.stringify(cuts))
      fs.writeFileSync(saved+'.stock',JSON.stringify(Object.fromEntries(inv.items().map(i=>[i.name,i.count]))))
    }
  }
  if (request.sandTrial) {
    const item = request.sandTrial
    bot.time = {isDay:true}
    const collected = saved + '.sand'
    const target = request.groundTrial ? new Vec3(0,63,1) : new Vec3(3,64,0)
    if (request.groundTrial) bot.entity.position.z = .98
    const read = bot.blockAt
    bot.game.gameMode = 'survival'
    bot.inventory.emptySlotCount = () => 35
    bot.inventory.items = () => fs.existsSync(collected) ? [{name:item,count:1}] : []
    bot.blockAt = p => {
      if (!p.equals(target)) return read(p)
      if (fs.existsSync(collected)) return {name:'air'}
      return {...read(target.offset(0,-1,0)), name:item, position:target}
    }
    bot.lookAt = async () => {}
    bot.blockAtCursor = () => bot.blockAt(target)
    bot.canDigBlock = () => true
    bot.dig = async block => {
      if (!block.position.equals(target)) throw Error('Unexpected dig')
      fs.writeFileSync(collected,'1',{flag:'wx'})
    }
  }
  if (request.keepPosition && fs.existsSync(saved)) {
    bot.entity.position = new Vec3(...JSON.parse(fs.readFileSync(saved, 'utf8')))
  }
  if (request.keepPosition) bot.once('end', () => {
    const {x,y,z} = bot.entity.position
    fs.writeFileSync(saved, JSON.stringify([x,y,z]))
  })
  setImmediate(() => { bot.emit('login'); bot.emit('spawn') })
  return bot
}
const send = event => console.log(JSON.stringify({v:1,...event}))
if (streaming) require('./bridge.cjs').scoutStream(createBot,send,()=>process.exit(0))
else session(request,createBot,send,()=>{})
