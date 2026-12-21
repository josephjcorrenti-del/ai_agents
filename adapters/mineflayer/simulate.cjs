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
  Object.assign(bot, {
    game: {dimension:'overworld'}, username: options.username, health: 20, food: 19,
    entity: {position: new Vec3(0.5, 64, 0.5), onGround: true, yaw:0},
    inventory: {items: () => []},
    waitForTicks: async () => {}, waitForChunksToLoad: async () => {},
    quit: () => bot.emit('end'), clearControlStates: () => {},
    blockAt: p => p.y < 64 || (request.obstacle && p.x === 0 && p.z === -1 && p.y === 64) ? {
      name: 'stone', material: 'mineable/pickaxe', transparent: false,
      shapes: [[0,0,0,1,1,1]], boundingBox: 'block', getProperties: () => ({})
    } : {name: 'air'},
    look: async yaw => { bot.entity.yaw = yaw },
    setControlState() {
      for (let i = 0; i < 40; i++) {
        if (i < (request.action === 'navigate' ? 5 : 25)) {
          bot.entity.position.x -= Math.sin(bot.entity.yaw) * 0.2
          bot.entity.position.z -= Math.cos(bot.entity.yaw) * 0.2
        }
        bot.emit('physicsTick')
      }
    }
  })
  if (streaming) bot.time = {isDay:true}
  if (request.craftTrial || request.pickTrial) {
    const file = saved + '.stock'
    const stock = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file,'utf8')) : request.pickTrial ? {oak_log:2,sand:1,crafting_table:2} : {oak_log:1,sand:1,crafting_table:1}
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
    bot.world = {raycast: () => table && bot.blockAt(table)}
    bot.equip = async item => { bot.heldItem = item }
    bot.lookAt = async p => { bot.aim = p.floored() }
    bot.blockAtCursor = () => bot.blockAt(table ?? bot.aim.offset(0,-1,0))
    bot.placeBlock = async (block, face) => {
      table = block.position.plus(face)
      fs.writeFileSync(site,JSON.stringify([table.x,table.y,table.z]),{flag:'wx'})
      bot.heldItem.count--
      bot.crafts++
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
