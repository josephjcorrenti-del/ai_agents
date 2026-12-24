'use strict'
// A small voxel world behind the real bridge. Only the game server is simulated: movement
// uses Minecraft physics, and vision, digging, crafting and safety checks are the real code.
const fs = require('node:fs')
const path = require('node:path')
const {EventEmitter} = require('node:events')
const {Vec3} = require('vec3')
const {Physics, PlayerState} = require('prismarine-physics')
const data = require('minecraft-data')('1.21.1')
const Block = require('prismarine-block')('1.21.1')
const WorldSync = require('prismarine-world/src/worldsync')
const {scoutStream} = require('./bridge.cjs')

const file = path.join(process.argv[2],'world.json')
const spec = JSON.parse(fs.readFileSync(file))
const drops = {stone:'cobblestone',grass_block:'dirt'}
const key = (x,y,z) => x+','+y+','+z

// Ground is grass over dirt over stone. Terraces raise it from a given X or Z onward.
function terrain() {
  const changed = new Map()
  const height = (x,z) => (spec.ground ?? 63) + (spec.terraces ?? []).reduce((h,t) =>
    h + ((t.axis === 'z' ? z : x) >= t.from ? t.rise : 0),0)
  for (const [x,z] of spec.trees ?? []) {
    const base = height(x,z)+1
    for (let y=base+3;y<=base+5;y++) for (let dx=-2;dx<=2;dx++) for (let dz=-2;dz<=2;dz++) {
      if (Math.abs(dx)+Math.abs(dz) <= (y === base+5 ? 1 : 3)) changed.set(key(x+dx,y,z+dz),'oak_leaves')
    }
    for (let y=base;y<base+5;y++) changed.set(key(x,y,z),'oak_log')
  }
  for (const [at,name] of Object.entries(spec.blocks ?? {})) changed.set(at,name)
  const name = (x,y,z) => {
    const known = changed.get(key(x,y,z))
    if (known) return known
    const top = height(x,z)
    if (y > top) return y === top+1 && spec.grass && (x*7+z*13)%spec.grass === 0 ? 'short_grass' : 'air'
    return y === top ? 'grass_block' : y > top-(spec.dirt ?? 3)-1 ? 'dirt' : 'stone'
  }
  return {name, changed}
}

function createBot(options) {
  const world = terrain(), cache = new Map(), bot = new EventEmitter()
  bot.setMaxListeners(0)
  const read = p => {
    const {x,y,z} = p.floored(), at = key(x,y,z)
    let block = cache.get(at)
    if (!block) {
      block = Block.fromStateId(world.name(x,y,z) === 'oak_leaves'
        ? data.blocksByName.oak_leaves.maxStateId : data.blocksByName[world.name(x,y,z)].defaultState,0)
      block.position = new Vec3(x,y,z)
      cache.set(at,block)
    }
    return block
  }
  const put = (p,name) => { world.changed.set(key(p.x,p.y,p.z),name); cache.delete(key(p.x,p.y,p.z)) }
  const controls = {forward:false,back:false,left:false,right:false,sprint:false,sneak:false,jump:false}
  Object.assign(bot,{
    version:'1.21.1', registry:data, username:options.username, health:spec.health ?? 20, food:spec.food ?? 20, entities:{},
    game:{dimension:'overworld',gameMode:'survival'}, time:{isDay:(spec.time ?? 0) < 13000,timeOfDay:spec.time ?? 0},
    entity:{position:new Vec3(...spec.start), velocity:new Vec3(0,-.0784,0), onGround:true, yaw:0, pitch:0,
      height:1.8, eyeHeight:1.62, effects:{}, attributes:{}},
    inventory:{}, QUICK_BAR_START:36, blockAt:read,
    waitForChunksToLoad: async () => {},
    waitForTicks: async n => { for (let i=0;i<n;i++) await new Promise(done => bot.once('physicsTick',done)) },
    setControlState: (name,value) => { controls[name] = value },
    clearControlStates: () => { for (const name in controls) controls[name] = false },
    look: async (yaw,pitch) => { bot.entity.yaw = yaw; bot.entity.pitch = pitch },
    lookAt: async point => {
      const d = point.minus(bot.entity.position.offset(0,bot.entity.eyeHeight,0))
      await bot.look(Math.atan2(-d.x,-d.z),Math.atan2(d.y,Math.hypot(d.x,d.z)))
    },
    canDigBlock: b => b.diggable && b.position.offset(.5,.5,.5).distanceTo(bot.entity.position.offset(0,1.65,0)) <= 5.1,
    stopDigging: () => {}
  })
  bot.world = {getBlock:read,raycast:WorldSync.prototype.raycast}
  require('mineflayer/lib/plugins/ray_trace')(bot)

  require('./craft-fixture.cjs').installGrid(bot,spec.stock ?? {})
  require('mineflayer/lib/plugins/craft')(bot)
  // The crafting fixture produces one result, so reset it for every new grid.
  const sync = bot._syncWindow
  bot._syncWindow = async window => {
    if (bot.inventory.slots.slice(1,10).some(Boolean)) bot.crafts = 0
    await sync(window)
  }
  let held = 36
  const slots = bot.inventory.slots
  Object.defineProperty(bot,'heldItem',{get: () => slots[held] ?? null})
  // Real items carry durability, the crafting fixture only names and counts.
  const items = bot.inventory.items
  bot.inventory.items = () => items().map(item => {
    const max = data.itemsByName[item.name].maxDurability
    if (max && item.maxDurability === undefined) Object.assign(item,{maxDurability:max,durabilityUsed:0,enchants:[]})
    return item
  })
  bot.equip = async item => { held = item.slot }
  bot.setQuickBarSlot = n => { held = bot.QUICK_BAR_START+n }
  const gain = name => {
    const stack = items().find(i => i.name === name)
    if (stack) return void stack.count++
    const slot = slots.findIndex((s,i) => i >= 10 && i < 36 && !s)
    slots[slot] = {name,count:1,slot,type:data.itemsByName[name].id}
  }
  // Drops follow vanilla: a random toss, gravity, friction, and pickup within one block
  // sideways and half a block vertically after ten ticks.
  let seed = (spec.seed ?? 1)+1, nextId = 1
  const random = () => { seed = (seed*48271)%2147483647; return seed/2147483647 }
  const solid = (x,y,z) => read(new Vec3(x,y,z)).boundingBox === 'block'
  const drop = (at,name) => {
    const id = nextId++
    bot.entities[id] = {id, name:'item', age:0, item:{name,count:1},
      position:at.offset(.25+random()*.5,.125+random()*.5,.25+random()*.5),
      velocity:new Vec3(random()*.2-.1,.2,random()*.2-.1), getDroppedItem() { return this.item }}
  }
  for (const [name,at] of spec.items ?? []) {
    drop(new Vec3(...at),name)
    Object.assign(bot.entities[nextId-1],{position:new Vec3(...at),velocity:new Vec3(0,0,0)})
  }
  const fall = () => {
    const me = bot.entity.position
    for (const item of Object.values(bot.entities)) {
      if (item.name !== 'item') continue
      const {position:p,velocity:v} = item
      v.y -= .04
      const hits = (x,y,z) => [-.125,.125].some(a => [-.125,.125].some(b => [0,.25].some(h => solid(x+a,y+h,z+b))))
      if (hits(p.x+v.x,p.y,p.z)) v.x = 0; else p.x += v.x
      if (hits(p.x,p.y,p.z+v.z)) v.z = 0; else p.z += v.z
      let landed = false
      if (hits(p.x,p.y+v.y,p.z)) {
        landed = v.y < 0
        if (landed && !hits(p.x,Math.floor(p.y),p.z)) p.y = Math.floor(p.y)
        v.y = 0
      } else p.y += v.y
      const drag = landed ? .588 : .98
      v.x *= drag; v.z *= drag; v.y *= .98
      if (++item.age > 10 && Math.abs(p.x-me.x) < 1.425 && Math.abs(p.z-me.z) < 1.425 && p.y < me.y+2.3 && p.y+.25 > me.y-.5) {
        delete bot.entities[item.id]
        gain(item.item.name)
      }
    }
  }
  bot.dig = async block => {
    if (!bot.canDigBlock(block) || !bot.blockAtCursor(5)?.position.equals(block.position)) throw Error('Simulated dig out of sight')
    const tool = bot.heldItem, yields = block.canHarvest(tool?.type ?? null)
    await bot.waitForTicks(5)
    put(block.position,'air')
    const above = block.position.offset(0,1,0)
    if (read(above).name === 'short_grass') put(above,'air')
    if (tool?.maxDurability && ++tool.durabilityUsed >= tool.maxDurability) slots[held] = null
    if (yields && block.name !== 'oak_leaves') drop(block.position,drops[block.name] ?? block.name)
  }
  bot.placeBlock = async (block,face) => {
    const item = bot.heldItem
    put(block.position.plus(face),item.name)
    if (!--item.count) slots[held] = null
  }

  // Containers keep their contents between connections.
  for (const at of Object.keys(spec.containers ?? {})) put(new Vec3(...at.split(',').map(Number)),'chest')
  bot.openContainer = async block => {
    const stock = spec.containers[key(block.position.x,block.position.y,block.position.z)]
    await bot.waitForTicks(2)
    bot.currentWindow = {
      containerItems: () => Object.entries(stock).map(([name,count]) => ({name,count,type:data.itemsByName[name].id})),
      withdraw: async (type,_,count) => {
        const {name} = data.items[type]
        if (!(stock[name] >= count)) throw Error('Simulated chest is short')
        for (let i=0;i<count;i++) gain(name)
        if (!(stock[name] -= count)) delete stock[name]
      },
      deposit: async (type,_,count) => {
        const {name} = data.items[type]
        if (spec.full) throw Error('Simulated chest is full')
        for (;count;count--) {
          const at = slots.findIndex(s => s?.name === name)
          if (!--slots[at].count) slots[at] = null
          stock[name] = (stock[name] ?? 0)+1
        }
      }
    }
    return bot.currentWindow
  }
  bot.consume = async () => {
    if (bot.food >= 20) throw Error('Food is full')
    await bot.waitForTicks(32)
    const {foodPoints} = data.foodsByName[bot.heldItem.name]
    ;(spec.eaten ??= []).push(bot.heldItem.name)
    if (!--bot.heldItem.count) slots[held] = null
    bot.food = Math.min(20,bot.food+foodPoints)
  }

  // Mobs walk straight at the player on the surface and hit once a second when close.
  for (const {name,at,health=20,hurts=3,speed=.115,steady=false} of spec.mobs ?? []) {
    const id = nextId++
    bot.entities[id] = {id,name,health,hurts,speed,steady,height:name === 'spider' ? .9 : 1.8,position:new Vec3(...at),wait:0,safe:0}
  }
  bot.attack = mob => {
    ;(spec.fought ??= []).push(mob.name)
    if (mob.safe > 0) return
    mob.safe = 10
    if (!mob.steady) mob.push = 6 // A hit throws it back about two blocks.
    mob.health -= bot.heldItem?.name === 'stone_pickaxe' ? 3 : 1
    if (mob.health <= 0) delete bot.entities[mob.id]
  }
  const prowl = () => {
    const me = bot.entity.position
    for (const mob of Object.values(bot.entities)) {
      if (!mob.speed) continue
      const p = mob.position, way = me.minus(p), flat = Math.hypot(way.x,way.z)
      mob.safe--; mob.wait--
      const pace = mob.push-- > 0 ? -.3 : mob.speed
      if ((flat > .9 || pace < 0) && flat < 24) for (const [x,z] of [[way.x/flat*pace,0],[0,way.z/flat*pace]]) {
        const next = [0,1,-1].find(dy => !solid(p.x+x,p.y+dy,p.z+z) && !solid(p.x+x,p.y+dy+1,p.z+z) && solid(p.x+x,p.y+dy-1,p.z+z))
        if (next !== undefined) { p.x += x; p.z += z; p.y += next }
      }
      if (mob.name === 'creeper') {
        mob.fuse = flat < 3 ? (mob.fuse ?? 0)+1 : 0
        if (mob.fuse < 30) continue
        delete bot.entities[mob.id]
        mob.hurts = 18; mob.wait = 0
      }
      if (flat < (mob.name === 'creeper' ? 4 : 1.4) && Math.abs(way.y) < 1.5 && mob.wait <= 0) {
        mob.wait = 20
        bot.health = Math.max(0,bot.health-mob.hurts)
        bot.emit('health')
        if (!bot.health) { spec.died = true; bot.emit('death') }
      }
    }
  }

  const physics = Physics(data,{getBlock:read})
  let open = true
  const tick = () => {
    if (!open) return
    physics.simulatePlayer(new PlayerState(bot,controls),{getBlock:read}).apply(bot)
    fall()
    prowl()
    bot.emit('physicsTick')
    // With mobs about, thinking time costs game time: one tick per 10 ms, five times the real pace.
    if (spec.mobs && bot.listenerCount('physicsTick') <= (spec.player ? 2 : 1)) return void setTimeout(tick,10)
    // Run fast while something is waiting for the game, otherwise idle.
    if (bot.listenerCount('physicsTick')) setImmediate(tick)
    else setTimeout(tick,1)
  }
  bot.quit = () => {
    open = false
    spec.start = bot.entity.position.toArray()
    spec.stock = Object.fromEntries(items().map(i => [i.name,i.count]))
    spec.blocks = Object.fromEntries(world.changed)
    Object.assign(spec,{seed,food:bot.food,health:bot.health})
    spec.items = Object.values(bot.entities).filter(e => e.name === 'item').map(e => [e.item.name,e.position.toArray()])
    fs.writeFileSync(file,JSON.stringify(spec))
    bot.emit('end')
  }
  // One scripted player who talks and moves, for live sessions.
  bot._client ??= new EventEmitter()
  bot.players = {}
  bot.chat = text => { (spec.said ??= []).push(text) }
  if (spec.player) {
    const {name,at,script=[]} = spec.player, uuid = 'owner-id'
    const body = {position:new Vec3(...at)}
    bot.players[name] = {username:name,uuid,entity:body}
    const first = bot.entity.position.clone(), todo = [...script]
    let waited = 0
    bot.on('physicsTick',() => {
      const next = todo[0]
      // Optional wait in ticks, counted once the other conditions hold.
      if (!next || bot.entity.position.distanceTo(first) < (next.after ?? 0) || (spec.said?.length ?? 0) < (next.replies ?? 0)) return
      if (waited++ < (next.wait ?? 0)) return
      waited = 0
      todo.shift()
      if (next.to) body.position = new Vec3(...next.to)
      if (next.gone) bot.players[name].entity = null
      if (next.night) bot.time.isDay = false
      if (next.time !== undefined) Object.assign(bot.time,{timeOfDay:next.time,isDay:next.time < 13000})
      if (next.say) bot._client.emit('playerChat',{sender:next.from ?? uuid,plainMessage:next.say})
    })
  }
  setImmediate(() => { bot.emit('login'); bot.emit('spawn'); tick() })
  return bot
}

scoutStream(createBot,event => fs.writeSync(1,JSON.stringify({v:1,...event})+'\n'),() => process.exit(0),process.argv[3] === '--live' ? 'live' : true)
  .catch(() => process.exit(2))
