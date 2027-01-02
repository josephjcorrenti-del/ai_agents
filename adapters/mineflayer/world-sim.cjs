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
const {current} = require('./knowledge.cjs')
const {savedWorld} = require('./saved-world.cjs')
const {scoutStream} = require('./bridge.cjs')
const {tame} = require('./mine.cjs')

const file = path.join(process.argv[2],'world.json')
const spec = JSON.parse(fs.readFileSync(file))
const drops = {stone:'cobblestone',grass_block:'dirt',iron_ore:'raw_iron',coal_ore:'coal',copper_ore:'raw_copper',gold_ore:'raw_gold',deepslate:'cobbled_deepslate',deepslate_iron_ore:'raw_iron',deepslate_coal_ore:'coal',deepslate_copper_ore:'raw_copper',lapis_ore:'lapis_lazuli',redstone_ore:'redstone',diamond_ore:'diamond',deepslate_gold_ore:'raw_gold',nether_quartz_ore:'quartz',melon:'melon_slice'}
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
  // A copy of a saved world, without its air.
  const saved = spec.saved && JSON.parse(fs.readFileSync(spec.saved))
  const name = (x,y,z) => {
    const known = changed.get(key(x,y,z))
    if (known) return known
    if (saved) return saved[key(x,y,z)] ?? (y < 50 ? 'stone' : 'air')
    // With `sea`, the listed rectangles are land and everything else is water three blocks deep.
    if (spec.sea && !spec.sea.some(([a,b,c,d]) => x >= a && x <= b && z >= c && z <= d)) {
      const level = spec.ground ?? 63
      return y > level ? 'air' : y > level-3 ? 'water' : 'dirt'
    }
    const top = height(x,z)
    if (y > top) return y === top+1 && spec.grass && (x*7+z*13)%spec.grass === 0 ? 'short_grass' : 'air'
    return y === top ? 'grass_block' : y > top-(spec.dirt ?? 3)-1 ? 'dirt' : 'stone'
  }
  return {name, changed}
}

function createBot(options) {
  let world = terrain()
  const real = spec.region && savedWorld(spec.region), cache = new Map(), bot = new EventEmitter()
  bot.setMaxListeners(0)
  const read = p => {
    const {x,y,z} = p.floored(), at = key(x,y,z)
    let block = cache.get(at)
    if (!block && real && !away && !world.changed.has(at)) {
      // As on a server, only chunks within the view distance are there.
      const here = bot.entity.position
      if (Math.max(Math.abs((x >> 4)-(here.x >> 4)),Math.abs((z >> 4)-(here.z >> 4))) > 10) return null
      const state = real(x,y,z)
      if (state === null) return null
      block = Block.fromStateId(state,0)
      block.position = new Vec3(x,y,z)
      cache.set(at,block)
    }
    if (!block) {
      const [name,age] = world.name(x,y,z).split(':'), kind = data.blocksByName[name] // An age may follow, as in wheat:7.
      block = Block.fromStateId(age ? kind.minStateId+Number(age) : name.endsWith('_leaves') ? kind.maxStateId : kind.defaultState,0)
      block.position = new Vec3(x,y,z)
      if (name.endsWith('_wall_sign')) block.getSignText = () => [spec.signs?.[at]?.text ?? '','']
      cache.set(at,block)
    }
    return block
  }
  // The other world: rock with lava at the bottom, and the rooms and blocks a check asks for. It begins at its portal.
  let away = false, held_up = false, inside = 0
  const home = world
  const beyond = spec.nether && (() => {
    const {gate,rooms=[],blocks={}} = spec.nether, changed = new Map()
    for (const [x1,y1,z1,x2,y2,z2] of rooms) for (let x=x1;x<=x2;x++) for (let y=y1;y<=y2;y++) for (let z=z1;z<=z2;z++) changed.set(key(x,y,z),'air')
    for (let n=-1;n<=2;n++) for (let h=-1;h<=3;h++) changed.set(key(gate[0]+n,gate[1]+h,gate[2]),n < 0 || n > 1 || h < 0 || h > 2 ? 'obsidian' : 'nether_portal')
    for (const [at,name] of Object.entries(blocks)) changed.set(at,name)
    return {changed,name:(x,y,z) => changed.get(key(x,y,z)) ?? (y < 32 ? 'lava' : 'netherrack')}
  })()
  function cross(to) {
    away = to === beyond
    const from = bot.entity.position.clone()
    world = to
    cache.clear()
    for (const id of Object.keys(bot.entities)) delete bot.entities[id]
    if (away) { spec.left = from.toArray(); bot.entity.position.update(new Vec3(...spec.nether.gate).offset(.5,0,.5)); spec.trips = (spec.trips ?? 0)+1 }
    else bot.entity.position.update(new Vec3(...spec.left))
    bot.entity.velocity.set(0,0,0)
    bot.game.dimension = away ? 'the_nether' : 'overworld'
    held_up = true
    highest = bot.entity.position.y
    if (away) for (const mob of spec.nether.mobs ?? []) conjure(mob)
    bot.emit('respawn')
  }
  // Four seconds in a portal take him across. Who has just come out of one has to leave it first.
  const ferry = () => {
    const near = read(bot.entity.position.offset(0,.1,0))?.name === 'nether_portal'
    if (!near) held_up = false
    inside = near && !held_up ? inside+1 : 0
    if (inside >= 80 && beyond) { inside = 0; cross(away ? home : beyond) }
  }
  const put = (p,name) => { world.changed.set(key(p.x,p.y,p.z),name); cache.delete(key(p.x,p.y,p.z)) }
  const controls = {forward:false,back:false,left:false,right:false,sprint:false,sneak:false,jump:false}
  Object.assign(bot,{
    version:'1.21.1', registry:data, username:options.username, health:spec.health ?? 20, food:spec.food ?? 20, entities:{},
    game:{dimension:'overworld',gameMode:'survival'}, time:{isDay:(spec.time ?? 0) < 13000,timeOfDay:spec.time ?? 0},
    entity:{position:new Vec3(...spec.start), velocity:new Vec3(0,-.0784,0), onGround:true, yaw:0, pitch:0,
      height:1.8, eyeHeight:1.62, effects:{}, attributes:{}},
    isRaining:!!spec.storm, thunderState:spec.storm ? 1 : 0, isSleeping:false,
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
    canDigBlock: b => {
      if (spec.fault === b.name) { spec.fault = null; throw Error('Simulated fault') } // Once. It ends the connection in the middle of a job.
      return b.diggable && b.position.offset(.5,.5,.5).distanceTo(bot.entity.position.offset(0,1.65,0)) <= 5.1
    },
    stopDigging: () => {}
  })
  bot.world = {getBlock:read,raycast:WorldSync.prototype.raycast}
  require('mineflayer/lib/plugins/ray_trace')(bot)

  bot.served = spec.recipes ?? []
  require('./craft-fixture.cjs').installGrid(bot,spec.stock ?? {})
  require('mineflayer/lib/plugins/craft')(bot)
  // The crafting fixture produces one result, so reset it for every new grid.
  const sync = bot._syncWindow
  bot._syncWindow = async window => {
    if (bot.inventory.slots.slice(1,bot.currentWindow ? 10 : 5).some(Boolean)) bot.crafts = 0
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
  const armor = {head:5,torso:6,legs:7,feet:8}
  for (const [place,name] of Object.entries(spec.armor ?? {})) slots[armor[place]] = {name,count:1,slot:armor[place],type:data.itemsByName[name].id}
  // Opened by mistake. While it stays open he can take nothing in hand.
  let stray = null
  // At a table the big grid takes the places where the bag has his armour, which is kept aside meanwhile.
  let kept = null
  const table = bot.openBlock, shut = bot.closeWindow
  bot.openBlock = async (...args) => {
    const window = await table(...args)
    if (window === bot.inventory) { kept = slots.slice(5,9); slots.fill(null,5,9) }
    return window
  }
  bot.closeWindow = (...args) => {
    const result = shut?.(...args)
    if (kept) { slots.splice(5,4,...kept); kept = null }
    return result
  }
  const close = bot.closeWindow
  bot.closeWindow = async window => { if (window !== stray) return close?.call(bot,window); stray = bot.currentWindow = null }
  bot.equip = async (item,place) => {
    if (stray) throw Error('Simulated window is open')
    if (armor[place]) {
      const off = slots[armor[place]]
      slots[armor[place]] = {...item,count:1,slot:armor[place]}
      if (!--item.count) slots[item.slot] = off ? {...off,slot:item.slot} : null
      return
    }
    held = item.slot
    if (item.name !== spec.nosy) return
    // Animals come from all sides at the very moment he wants to place this, and go away again.
    spec.nosy = null
    const pigs = [[1,0],[-1,0],[0,1],[0,-1]].map(([x,z],i) => ({id:9990+i,name:'pig',position:bot.entity.position.offset(x,0,z)}))
    for (const pig of pigs) bot.entities[pig.id] = pig
    void bot.waitForTicks(10).then(() => { for (const pig of pigs) delete bot.entities[pig.id] })
  }
  bot.unequip = async () => { held = Array.from({length:9},(_,i) => bot.QUICK_BAR_START+i).find(i => !slots[i]) ?? held }
  bot.setQuickBarSlot = n => { held = bot.QUICK_BAR_START+n }
  const gain = name => {
    const stack = items().find(i => i.name === name)
    if (stack && !data.itemsByName[name].maxDurability) return void stack.count++ // Tools do not stack.
    const slot = slots.findIndex((s,i) => i >= 10 && i < 36 && !s)
    return slots[slot] = {name,count:1,slot,type:data.itemsByName[name].id}
  }
  // Drops follow vanilla: a random toss, gravity, friction, and pickup within one block
  // sideways and half a block vertically after ten ticks.
  let seed = (spec.seed ?? 1)+1, nextId = 1
  const random = () => { seed = (seed*48271)%2147483647; return seed/2147483647 }
  const solid = (x,y,z) => read(new Vec3(x,y,z))?.boundingBox !== 'empty' // Nothing falls where the world is not loaded.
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
  const planted = {wheat_seeds:'wheat',carrot:'carrots',potato:'potatoes',pumpkin_seeds:'pumpkin_stem',melon_seeds:'melon_stem',beetroot_seeds:'beetroots'}
  const yielded = {wheat:['wheat','wheat_seeds'],carrots:['carrot','carrot','carrot'],potatoes:['potato','potato','potato'],beetroots:['beetroot','beetroot_seeds','beetroot_seeds']}
  // Sand and gravel come down when what they lie on goes.
  const loose = b => ['sand','red_sand','gravel'].includes(b?.name), empty = p => read(p)?.boundingBox === 'empty'
  const slides = new Map()
  const loosen = p => { const up = p.offset(0,1,0); if (loose(read(up)) && empty(p)) slides.set(key(up.x,up.y,up.z),{at:up,wait:2}) }
  const hurt = n => { bot.health = Math.max(0,bot.health-n); bot.emit('health'); if (!bot.health) { spec.died = true; bot.emit('death') } }
  let choking = 0
  const slump = () => {
    for (const [at,s] of [...slides]) if (!s.wait--) {
      slides.delete(at)
      if (!loose(read(s.at)) || !empty(s.at.offset(0,-1,0))) continue
      const id = nextId++
      bot.entities[id] = {id,name:'falling_block',block:read(s.at).name,position:s.at.offset(.5,0,.5),speed:0}
      put(s.at,'air'); loosen(s.at)
    }
    for (const e of Object.values(bot.entities)) if (e.name === 'falling_block') {
      e.speed += .04
      const under = new Vec3(e.position.x,Math.ceil(e.position.y-1e-6)-1,e.position.z).floored()
      if (e.position.y-e.speed > under.y+1) { e.position.y -= e.speed; continue }
      if (empty(under)) { e.position.y -= e.speed; continue }
      delete bot.entities[e.id]
      put(under.offset(0,1,0),e.block); bot.emit('blockUpdate',null,read(under.offset(0,1,0)))
    }
    if (!loose(read(bot.entity.position.offset(0,1.62,0)))) choking = 0
    else if (++choking%10 === 0) { spec.choked = (spec.choked ?? 0)+1; hurt(1) }
  }
  for (const at of spec.slides ?? []) slides.set(at,{at:new Vec3(...at.split(',').map(Number)),wait:spec.slideAfter ?? 60})
  spec.slides = []
  const hearths = new Set() // Furnaces that go on burning while he is away.
  const hung = new Map() // Torches he placed, and the block each hangs on.
  bot.dig = async block => {
    const inside = [.07,1.62].some(h => bot.entity.position.offset(0,h,0).floored().equals(block.position)) // Buried in it.
    if (!bot.canDigBlock(block) || !inside && block.shapes.length && !bot.blockAtCursor(5)?.position.equals(block.position)) throw Error('Simulated dig out of sight')
    if (yielded[block.name] || block.name === 'sugar_cane') {
      await bot.waitForTicks(1)
      if (yielded[block.name]) {
        put(block.position,'air')
        for (const name of Number(block.getProperties().age) === (block.name === 'beetroots' ? 3 : 7) ? yielded[block.name] : yielded[block.name].slice(-1)) drop(block.position,name)
      }
      // A stalk breaks from the cut upwards.
      else for (let p=block.position; read(p).name === 'sugar_cane'; p=p.offset(0,1,0)) { put(p,'air'); drop(p,'sugar_cane') }
      return
    }
    const tool = bot.heldItem, yields = block.canHarvest(tool?.type ?? null)
    await bot.waitForTicks(5)
    if (tool?.gone) {
      // The server knows that this tool has broken. It gives the block back.
      const was = read(block.position).name
      put(block.position,'air'); spec.ghosts = (spec.ghosts ?? 0)+1
      void bot.waitForTicks(2).then(() => put(block.position,was))
      return
    }
    if (block.name === 'chest') {
      // The other half stays as a single one. What was in the chest is gone.
      const own = key(block.position.x,block.position.y,block.position.z), {facing} = block.getProperties()
      const other = spec.halves?.[own] ?? Object.keys(spec.halves ?? {}).find(k => spec.halves[k] === own)
      if (Object.keys(spec.containers[spec.halves?.[own] ?? own] ?? {}).length) throw Error('Simulated chest is not empty')
      delete spec.containers[own]
      if (other) { delete spec.halves[own]; delete spec.halves[other]; spec.containers[other] = {}; lay(new Vec3(...other.split(',').map(Number)),facing,'single') }
    }
    put(block.position,'air'); loosen(block.position)
    seep(block.position)
    for (const [dx,dz] of [[1,0],[-1,0],[0,1],[0,-1]]) {
      const beside = block.position.offset(dx,0,dz), stem = read(beside).name
      if (['pumpkin','melon'].includes(block.name) && stem === `attached_${block.name}_stem`) put(beside,block.name+'_stem:7')
    }
    // So does a sign.
    for (const [at,{facing}] of Object.entries(spec.signs ?? {})) {
      const p = new Vec3(...at.split(',').map(Number)), [dx,dz] = {north:[0,-1],south:[0,1],west:[-1,0],east:[1,0]}[facing]
      if (!p.offset(-dx,0,-dz).equals(block.position)) continue
      delete spec.signs[at]; put(p,'air'); drop(p,'oak_sign')
    }
    // A torch falls when what it hangs on goes.
    for (const [torch,wall] of hung) if (wall.equals(block.position)) {
      hung.delete(torch)
      if (!read(torch).name.endsWith('torch')) continue
      put(torch,'air'); drop(torch,'torch'); spec.knocked = (spec.knocked ?? 0)+1
    }
    const above = block.position.offset(0,1,0)
    if (read(above).name === 'short_grass') put(above,'air')
    if (block.name.endsWith('_bed')) for (const [dx,dz] of [[1,0],[-1,0],[0,1],[0,-1]]) if (read(block.position.offset(dx,0,dz)).name === block.name) put(block.position.offset(dx,0,dz),'air')
    // As from a real server, he hears a little later that a tool has broken.
    if (tool?.maxDurability && tool.durabilityUsed+1 >= tool.maxDurability) {
      tool.gone = true
      void bot.waitForTicks(2).then(() => { const at = slots.indexOf(tool); if (at >= 0) slots[at] = null })
    } else if (tool?.maxDurability) tool.durabilityUsed++
    if (['short_grass','tall_grass'].includes(block.name)) { if (random() < 1/8) drop(block.position,'wheat_seeds') }
    else if (yields && block.name !== 'oak_leaves') drop(block.position,drops[block.name] ?? block.name)
  }
  // As on a server: it faces him, and joins a single one beside it that faces the same way. Clockwise comes first.
  const round = ['north','east','south','west'], steps = [[0,-1],[1,0],[0,1],[-1,0]]
  const lay = (p,facing,type) => put(p,'chest:'+(['north','south','west','east'].indexOf(facing)*6+['single','left','right'].indexOf(type)*2+1))
  const chest = p => {
    const looks = [0,3,2,1][((Math.round(bot.entity.yaw/(Math.PI/2))%4)+4)%4], front = (looks+2)%4, facing = round[front]
    for (const [turn,mine,other] of [[1,'left','right'],[3,'right','left']]) {
      const [x,z] = steps[(front+turn)%4], q = p.offset(x,0,z), beside = read(q), known = beside.name === 'chest' && beside.getProperties()
      if (!known || known.type !== 'single' || known.facing !== facing) continue
      lay(q,facing,other)
      ;(spec.halves ??= {})[key(p.x,p.y,p.z)] = key(q.x,q.y,q.z)
      packed.delete(key(q.x,q.y,q.z)) // Now there is room again.
      return lay(p,facing,mine)
    }
    lay(p,facing,'single')
  }
  bot.placeBlock = async (block,face) => {
    const item = bot.heldItem
    if (/^(furnace|crafting_table|chest)$/.test(block.name) && !controls.sneak && !item.name.endsWith('_sign')) {
      stray = bot.currentWindow = {}
      throw Error('Simulated block opens instead')
    }
    const spot = block.position.plus(face)
    // As in the game, nothing solid goes where somebody stands.
    if (!item.name.endsWith('torch') && Object.values(bot.entities).some(e => e !== bot.entity && e.speed && Math.abs(e.position.x-spot.x-.5) < .8 && Math.abs(e.position.z-spot.z-.5) < .8 && e.position.y < spot.y+1 && e.position.y+(e.height ?? 1.8) > spot.y)) throw Error('Simulated body in the way')
    if (planted[item.name] && (block.name !== 'farmland' || read(block.position.plus(face)).name !== 'air')) throw Error('Simulated planting refused')
    if (item.name.endsWith('_bed')) {
      // The other half goes the way he looks.
      const {yaw} = bot.entity, at = block.position.plus(face)
      const way = [[0,-1],[-1,0],[0,1],[1,0]][((Math.round(yaw/(Math.PI/2))%4)+4)%4]
      // As from a real server, the head end arrives later than the foot.
      void bot.waitForTicks(3).then(() => put(at.offset(way[0],0,way[1]),item.name))
    }
    if (item.name.endsWith('_sign')) {
      if (!controls.sneak) throw Error('Simulated chest opens instead')
      const at = block.position.plus(face)
      ;(spec.signs ??= {})[key(at.x,at.y,at.z)] = {facing:face.z < 0 ? 'north' : face.z > 0 ? 'south' : face.x < 0 ? 'west' : 'east',text:''}
      nail(spec.signs)
    } else if (item.name === 'chest') chest(block.position.plus(face))
    else put(block.position.plus(face),planted[item.name] ? planted[item.name]+':0' : item.name)
    if (item.name === 'torch') hung.set(block.position.plus(face),block.position)
    if (item.name === 'chest') { const p = block.position.plus(face); (spec.containers ??= {})[key(p.x,p.y,p.z)] = {} }
    if (!--item.count) slots[held] = null
  }

  // Thrown away for good.
  bot.toss = async (type,_,count) => {
    for (;count;count--) {
      const i = slots.findIndex(s => s && data.itemsByName[s.name].id === type)
      if (!--slots[i].count) slots[i] = null
    }
  }
  bot.activateBlock = async block => {
    if (/_door$/.test(block.name)) {
      // Both halves swing together.
      await bot.waitForTicks(1)
      const kind = data.blocksByName[block.name]
      for (const h of [-1,0,1]) {
        const p = block.position.offset(0,h,0), now = read(p)
        if (now.name !== block.name) continue
        const wanted = {...now.getProperties(),open:!now.getProperties().open}
        for (let i=0;i<=kind.maxStateId-kind.minStateId;i++) {
          const props = Block.fromStateId(kind.minStateId+i,0).getProperties()
          if (Object.entries(wanted).every(([k,v]) => props[k] === v)) { put(p,`${block.name}:${i}`); break }
        }
      }
      return
    }
    if (bot.heldItem?.name === 'flint_and_steel' && block.name === 'obsidian') {
      // Fire in a whole frame of obsidian, two wide and three high, opens the portal.
      const on = (x,z,n,h) => block.position.offset(x*n,h,z*n), dark = p => read(p).name === 'obsidian', empty = p => read(p).name === 'air'
      for (const [x,z] of [[1,0],[0,1]]) for (const from of [0,-1]) {
        const at = (n,h) => on(x,z,n+from,h), hole = [0,1].flatMap(n => [1,2,3].map(h => at(n,h)))
        if (![[0,0],[1,0],[0,4],[1,4],...[1,2,3].flatMap(h => [[-1,h],[2,h]])].every(([n,h]) => dark(at(n,h))) || !hole.every(empty)) continue
        for (const p of hole) put(p,'nether_portal:'+(z ? 1 : 0))
        spec.portal = true
        return
      }
      return
    }
    if (!bot.heldItem?.name.endsWith('_hoe') || !['dirt','grass_block'].includes(block.name) || read(block.position.offset(0,1,0)).name !== 'air') return
    await bot.waitForTicks(1)
    put(block.position,'farmland')
  }
  // The server looks along his view by itself, for still water with an empty bucket and for a block with a full one.
  bot.activateItem = () => {
    const from = bot.entity.position.offset(0,1.62,0), {yaw,pitch} = bot.entity
    const way = new Vec3(-Math.sin(yaw)*Math.cos(pitch),Math.sin(pitch),-Math.cos(yaw)*Math.cos(pitch))
    const swap = name => { slots[held] = {...slots[held],name,count:1,type:data.itemsByName[name].id} }
    for (let far=0;far<4.5;far+=.05) {
      const at = from.plus(way.scaled(far)).floored(), block = read(at)
      if (bot.heldItem.name === 'bucket' && block.name === 'water' && Number(block.getProperties().level) === 0) { if (spec.fluids) { put(at,'air'); springs.delete(key(at.x,at.y,at.z)); ebb = 10 }; return swap('water_bucket') }
      if (block.boundingBox !== 'block') continue
      if (bot.heldItem.name === 'water_bucket') { const w = at.offset(0,1,0); put(w,'water'); if (spec.fluids) springs.set(key(w.x,w.y,w.z),{at:w,age:0}); swap('bucket') }
      return
    }
  }

  // Water he pours out runs seven blocks over level ground and down where there is none, and makes stone of lava. When he takes it back it runs off.
  // Lava runs into holes beside it, burns what falls into it, and hurts.
  const springs = new Map(), streams = new Map()
  let ebb = 0, tide = 0
  const still = b => b.name === 'lava' && Number(b.getProperties().level) === 0
  const six = [[0,1,0],[0,-1,0],[1,0,0],[-1,0,0],[0,0,1],[0,0,-1]]
  const harden = p => { for (const d of six) { const q = p.offset(...d), b = read(q); if (b.name === 'lava') { put(q,still(b) ? 'obsidian' : 'cobblestone'); if (still(b)) spec.hardened = (spec.hardened ?? 0)+1 } } }
  const airy = p => ['air','cave_air'].includes(read(p).name)
  const flood = () => {
    if (!spec.fluids) return
    tide++
    if (ebb && !--ebb) { for (const p of streams.values()) put(p,'air'); streams.clear(); for (const s of springs.values()) s.age = 0 }
    if (!ebb) for (const s of springs.values()) if (s.age++ % 5 === 0) {
      harden(s.at)
      const seen = new Set([key(s.at.x,s.at.y,s.at.z)])
      let ring = [[s.at,0]]
      while (ring.length) {
        const next = []
        for (const [p,far] of ring) {
          const under = p.offset(0,-1,0), falls = airy(under) || streams.has(key(under.x,under.y,under.z))
          for (const q of falls ? [under] : far < 7 && far < s.age/5 ? [[1,0],[-1,0],[0,1],[0,-1]].map(([x,z]) => p.offset(x,0,z)) : []) {
            const at = key(q.x,q.y,q.z)
            if (seen.has(at) || !(airy(q) || streams.has(at))) continue
            seen.add(at); next.push([q,falls ? 0 : far+1])
            if (!streams.has(at)) { streams.set(at,q); put(q,'water:'+(falls ? 8 : far+1)); harden(q) }
          }
        }
        ring = next
      }
    }
    const me = bot.entity.position
    if (tide%10 === 0 && [0,1].some(h => [-.29,.29].some(a => [-.29,.29].some(b => read(new Vec3(me.x+a,me.y+h+.01,me.z+b)).name === 'lava')))) { spec.burnt = (spec.burnt ?? 0)+1; hurt(4) }
    for (const e of Object.values(bot.entities)) if (e.name === 'item' && read(e.position)?.name === 'lava') { delete bot.entities[e.id]; spec.lost = (spec.lost ?? 0)+1 }
  }
  const seep = p => { if (spec.fluids && six.some(d => d[1] >= 0 && still(read(p.offset(...d))))) void bot.waitForTicks(30).then(() => { if (read(p).name === 'air') { put(p,'lava:2'); spec.seeped = (spec.seeped ?? 0)+1 } }) }

  // Everybody asleep ends the night and the storm. With someone awake he only lies there.
  bot.sleep = async bed => {
    if (![[1,0],[-1,0],[0,1],[0,-1]].some(([x,z]) => read(bed.position.offset(x,0,z)).name === bed.name)) throw Error("there's only half bed")
    if (Object.values(bot.entities).some(e => e.speed && e.position.distanceTo(bot.entity.position) < 8)) throw Error('there are monsters nearby')
    bot.isSleeping = true
    ;(spec.slept ??= []).push(bot.time.timeOfDay)
    if (!spec.awake) void bot.waitForTicks(100).then(() => { Object.assign(bot,{isRaining:false,thunderState:0,isSleeping:false}); bot.time.isDay = true; bot.time.timeOfDay %= 12000 })
  }
  bot.wake = async () => { bot.isSleeping = false }

  // Containers keep their contents between connections. With `full` the first ones take nothing more.
  const packed = new Set(spec.full ? Object.keys(spec.containers ?? {}) : [])
  for (const at of Object.keys(spec.containers ?? {})) put(new Vec3(...at.split(',').map(Number)),spec.halves?.[at] ? 'chest:23' : Object.values(spec.halves ?? {}).includes(at) ? 'chest:21' : 'chest') // Double ones face east.
  // The owner's signs: where, which way they face and what is on them.
  const nail = signs => { for (const [at,{facing}] of Object.entries(signs)) put(new Vec3(...at.split(',').map(Number)),'oak_wall_sign:'+(['north','south','west','east'].indexOf(facing)*2+1)) }
  nail(spec.signs ?? {})
  bot.updateSign = (sign,text) => { spec.signs[key(sign.position.x,sign.position.y,sign.position.z)].text = text }
  bot.openContainer = async block => {
    const own = key(block.position.x,block.position.y,block.position.z), home = spec.halves?.[own] ?? own
    const stock = spec.containers[home]
    if (spec.jam?.[home] && !--spec.jam[home]) throw Error('Simulated chest does not open') // Only that once.
    // Wear of the tools in here, as uses gone. The last ones in the chest are the worn ones.
    const worn = ((spec.worn ??= {})[home] ??= {})
    const used = (name,n) => { const known = worn[name] ?? []; return [...Array(Math.max(0,n-known.length)).fill(0),...known] }
    const listed = () => Object.entries(stock).flatMap(([name,count]) => {
      const type = data.itemsByName[name].id, maxDurability = data.itemsByName[name].maxDurability
      return maxDurability ? used(name,count).map(durabilityUsed => ({name,count:1,type,maxDurability,durabilityUsed,enchants:[]})) : [{name,count,type}]
    }).map((item,slot) => ({...item,slot}))
    let cells = listed() // As in a real chest, what is taken out leaves its place empty.
    await bot.waitForTicks(2)
    bot.transfer = async ({itemType,sourceStart}) => {
      const tool = cells[sourceStart]
      if (tool?.type !== itemType || !tool.maxDurability) throw Error('Simulated chest has no such tool')
      cells[sourceStart] = null
      const wear = used(tool.name,stock[tool.name])
      wear.splice(wear.indexOf(tool.durabilityUsed),1)
      worn[tool.name] = wear
      Object.assign(gain(tool.name),{maxDurability:tool.maxDurability,durabilityUsed:tool.durabilityUsed,enchants:[]})
      if (!--stock[tool.name]) delete stock[tool.name]
    }
    bot.currentWindow = {
      containerItems: () => cells.filter(i => i && stock[i.name]).map(i => i.maxDurability ? i : {...i,count:stock[i.name]}),
      withdraw: async (type,_,count) => {
        const {name} = data.items[type]
        if (!(stock[name] >= count)) throw Error('Simulated chest is short')
        for (let i=0;i<count;i++) gain(name)
        if (!(stock[name] -= count)) delete stock[name]
      },
      deposit: async (type,_,count) => {
        const {name} = data.items[type]
        if (packed.has(home)) throw Error('Simulated chest is full')
        for (;count;count--) {
          const at = slots.findIndex(s => s?.name === name)
          if (data.itemsByName[name].maxDurability) worn[name] = [...used(name,stock[name] ?? 0),slots[at].durabilityUsed ?? 0]
          if (!--slots[at].count) slots[at] = null
          stock[name] = (stock[name] ?? 0)+1
        }
        cells = listed()
      }
    }
    return bot.currentWindow
  }
  // Hoppers feed a furnace from two chests and empty it into a third. Ten times as fast as a real one.
  if (spec.smelter) {
    const {ore,fuel,smelted} = spec.smelter, became = {raw_iron:'iron_ingot',raw_copper:'copper_ingot',raw_gold:'gold_ingot'}
    let ticks = 0
    bot.on('physicsTick',() => {
      if (++ticks%20) return
      const from = spec.containers[ore], coal = spec.containers[fuel], raw = Object.keys(from).find(n => became[n]), lump = Object.keys(coal).find(n => ['coal','charcoal'].includes(n))
      if (!raw || !(spec.smelter.heat > 0) && !lump) return
      if (!(spec.smelter.heat > 0)) { spec.smelter.heat = 8; if (!--coal[lump]) delete coal[lump] }
      spec.smelter.heat--
      if (!--from[raw]) delete from[raw]
      spec.containers[smelted][became[raw]] = (spec.containers[smelted][became[raw]] ?? 0)+1
    })
  }
  const ovens = new Map(), burns = Object.fromEntries(Object.entries(current().fuels).map(([k,n]) => [k,n*200])) // What is left in a furnace keeps burning.
  bot.openFurnace = async block => {
    const at = key(block.position.x,block.position.y,block.position.z)
    if (!ovens.has(at)) ovens.set(at,{input:spec.furnace?.input ?? null,fuel:spec.furnace?.fuel ?? null,output:null,cooked:0,heat:0})
    const cell = ovens.get(at)
    const typed = item => item && {...item,type:data.itemsByName[item.name].id}
    const burn = () => {
      if (!cell.input || !cell.fuel && !cell.heat) return
      if (!cell.heat) { cell.heat = burns[cell.fuel.name] ?? burns.$planks; if (!--cell.fuel.count) cell.fuel = null }
      cell.heat--
      if (++cell.cooked%200) return
      cell.output = {name:Object.entries(current().recipes).find(([,r]) => r.smelt && (r.inputs[0].item === cell.input.name || r.inputs[0].item === '$log' && current().wood[cell.input.name]))[0],count:(cell.output?.count ?? 0)+1}
      if (!--cell.input.count) cell.input = null
    }
    hearths.delete(cell)
    bot.on('physicsTick',burn)
    const put = slot => async (type,_,n) => {
      const {name} = data.items[type]
      for (let i=0;i<n;i++) { const at = slots.findIndex(s => s?.name === name); if (!--slots[at].count) slots[at] = null }
      cell[slot] = {name,count:n}
    }
    const take = slot => async () => { for (let i=0;i<cell[slot].count;i++) gain(cell[slot].name); cell[slot] = null }
    return {inputItem:() => cell.input,fuelItem:() => typed(cell.fuel),outputItem:() => cell.output,close:() => { bot.off('physicsTick',burn); if (cell.input) { cell.left = burn; hearths.add(cell) }; if (spec.furnace) spec.furnace.fuel = cell.fuel },
      putFuel:put('fuel'),putInput:put('input'),takeOutput:take('output'),takeInput:take('input'),takeFuel:take('fuel')}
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
  const conjure = ({name,at,health=20,hurts=3,speed=.115,steady=false,bow=false,sighted=false,strays=false}) => {
    const id = nextId++
    bot.entities[id] = {id,name,health,hurts,speed,steady,bow,sighted,strays,height:{spider:.9,cave_spider:.5}[name] ?? 1.8,position:new Vec3(...at),wait:0,safe:0}
  }
  for (const mob of spec.mobs ?? []) conjure(mob)
  // Animals wander about, and run when hit.
  for (const {name='sheep',at,color=0} of spec.animals ?? []) {
    const id = nextId++
    bot.entities[id] = {id,name,color,health:8,height:1.3,position:new Vec3(...at),safe:0,panic:0,stroll:0,metadata:{17:color}}
  }
  const graze = () => {
    for (const e of Object.values(bot.entities)) {
      if (e.name !== 'sheep') continue
      e.safe--
      if (![-.44,.44].some(a => [-.44,.44].some(b => solid(e.position.x+a,e.position.y-.05,e.position.z+b)))) { e.position.y -= .25; continue }
      const p = e.position, away = p.minus(bot.entity.position), flat = Math.hypot(away.x,away.z) || 1
      // As in the game: a stroll every few seconds, and five seconds of panic after a hit.
      if (e.panic-- > 0) { if (e.panic%25 === 0) e.turn = Math.atan2(away.z,away.x)+(random()-.5)*3 }
      else if (e.stroll-- <= 0) { e.turn = null; if (random() < 1/120) { e.turn = random()*6.3; e.stroll = 60 } }
      const pace = e.panic > 0 ? .2 : .08
      const [x,z] = e.turn ? [Math.cos(e.turn)*pace,Math.sin(e.turn)*pace] : [0,0]
      for (const [a,b] of [[x,0],[0,z]]) {
        const next = [0,1,-1].find(dy => !solid(p.x+a,p.y+dy,p.z+b) && !read(new Vec3(p.x+a,p.y+dy-1,p.z+b)).name.endsWith('_fence') && solid(p.x+a,p.y+dy-1,p.z+b))
        if (next !== undefined) { p.x += a; p.z += b; p.y += next }
      }
    }
  }
  bot.attack = mob => {
    if (mob.name === 'sheep') {
      if (mob.safe > 0) return
      mob.safe = 10; mob.panic = 100
      mob.health -= current().weapons[bot.heldItem?.name]?.damage ?? 1
      ;(spec.weapons ??= []).push(bot.heldItem?.name ?? 'hand')
      if (mob.health > 0) return
      delete bot.entities[mob.id]
      ;(spec.hunted ??= []).push(mob.color)
      const coat = {0:'white',8:'light_gray',7:'gray',15:'black',12:'brown',6:'pink'}[mob.color]
      drop(mob.position.offset(-.5,0,-.5),coat+'_wool')
      bot.emit('entityDead',mob)
      return
    }
    ;(spec.fought ??= []).push(mob.name)
    if (mob.safe > 0) return
    mob.safe = 10
    if (!mob.steady) mob.push = 6 // A hit throws it back about two blocks.
    mob.health -= current().weapons[bot.heldItem?.name]?.damage ?? 1
    if (mob.health <= 0) delete bot.entities[mob.id]
  }
  // As in the game: poison hurts every 25 ticks and never kills. A spawner wakes when he is within 16 blocks.
  const poison = data.effectsByName.Poison.id, lairs = Object.entries(spec.blocks ?? {}).filter(([,name]) => name === 'spawner').map(([at]) => new Vec3(...at.split(',').map(Number)))
  bot.findBlocks = ({matching,maxDistance}) => typeof matching === 'number' ? [...world.changed].filter(([,n]) => data.blocksByName[n.split(':')[0]].id === matching).map(([at]) => new Vec3(...at.split(',').map(Number)))
    .filter(p => p.distanceTo(bot.entity.position) <= maxDistance) : lairs.filter(p => p.distanceTo(bot.entity.position) <= maxDistance && matching(read(p)))
  let brood = 0
  let calm = 0
  const haunt = () => {
    // As in the game, with a full stomach. Only on request, so that other checks stay as hard as they were.
    if (spec.heals && ++calm % 80 === 0 && bot.food >= 18 && bot.health > 0 && bot.health < 20) { bot.health = Math.min(20,bot.health+1); bot.emit('health') }
    const sick = bot.entity.effects[poison]
    if (sick) {
      if (sick.duration-- % 25 === 0 && bot.health > 1) { bot.health = Math.max(1,bot.health-1); bot.emit('health') }
      if (sick.duration <= 0) delete bot.entity.effects[poison]
    }
    for (const p of lairs) if (p.distanceTo(bot.entity.position) <= 16 && !tame(bot,p) && brood++ % 200 === 0 && Object.values(bot.entities).filter(e => e.name === 'cave_spider').length < 4) {
      const id = nextId++
      bot.entities[id] = {id,name:'cave_spider',health:12,hurts:2,speed:.14,height:.5,position:p.offset(1.5,0,.5),wait:0,safe:0}
      spec.woken = true
    }
  }
  let clock = 0, bitten = -99, blow = 0
  const prowl = () => {
    clock++
    const me = bot.entity.position
    for (const mob of Object.values(bot.entities)) {
      if (!mob.speed) continue
      const p = mob.position, way = me.minus(p), flat = Math.hypot(way.x,way.z)
      mob.safe--; mob.wait--
      if (mob.strays && way.norm() < 4) mob.met = true
      if (mob.met && way.norm() > 10) { delete bot.entities[mob.id]; continue } // It has lost him, and goes away.
      if (mob.sighted) {
        // As in the game, it comes only once it has seen him.
        const from = p.offset(0,(mob.height ?? 1.8)*.85,0), line = me.offset(0,1.2,0).minus(from)
        if (line.norm() > 16 || bot.world.raycast(from,line.clone().normalize(),line.norm())) continue
        mob.sighted = false
      }
      if (mob.name === 'piglin' && slots.slice(5,9).some(i => /^golden_/.test(i?.name ?? ''))) continue // It respects gold.
      if (mob.name === 'ghast') {
        // It hovers and spits fire every three seconds at whom it sees.
        const from = p.offset(0,1,0), line = me.offset(0,1.2,0).minus(from)
        if (mob.wait > 0 || line.norm() > 40 || bot.world.raycast(from,line.clone().normalize(),line.norm())) continue
        mob.wait = 60; spec.spat = (spec.spat ?? 0)+1
        bot.health = Math.max(0,bot.health-mob.hurts); bot.emit('health')
        if (!bot.health) { spec.died = true; bot.emit('death') }
        continue
      }
      if (mob.name === 'phantom') {
        // Out of the sky, a bite, and up again. Too fast to run from.
        const up = mob.push-- > 0, goal = up ? me.offset(6,9,0) : me.offset(0,.6,0), to = goal.minus(p), far = to.norm() || 1
        const next = p.plus(to.scaled(Math.min(1,.35/far)))
        if (!solid(next.x,next.y,next.z)) p.update(next)
        if (!up && flat < 1.2 && Math.abs(me.y-p.y) < 1.5 && mob.wait <= 0) { mob.wait = 20; mob.push = 40; bot.health = Math.max(0,bot.health-mob.hurts); bot.emit('health'); if (!bot.health) { spec.died = true; bot.emit('death') } }
        continue
      }
      // An archer stops ten blocks away and shoots every two seconds when it sees him. Iron armour takes about half.
      const eyes = p.offset(0,1.5,0), aim = me.offset(0,1.2,0).minus(eyes), seen = mob.bow && aim.norm() < 15 && !bot.world.raycast(eyes,aim.clone().normalize(),aim.norm())
      if (seen && mob.wait <= 0) { mob.wait = 40; bot.health = Math.max(0,bot.health-mob.hurts); bot.emit('health'); if (!bot.health) { spec.died = true; bot.emit('death') } }
      const pace = mob.push-- > 0 ? -.3 : seen && flat < 10 ? 0 : mob.speed
      const swelling = mob.name === 'creeper' && mob.fuse > 0
      if ((flat > .9 || pace < 0) && flat < 24 && (!swelling || pace < 0)) for (const [x,z] of [[way.x/flat*pace,0],[0,way.z/flat*pace]]) {
        const next = [0,1,-1].find(dy => !solid(p.x+x,p.y+dy,p.z+z) && !solid(p.x+x,p.y+dy+1,p.z+z) && solid(p.x+x,p.y+dy-1,p.z+z))
        if (next !== undefined) { p.x += x; p.z += z; p.y += next }
      }
      if (mob.name === 'creeper') {
        // It stands still once it swells, calms down when he is more than seven blocks away, and hurts less from further off.
        const far = p.distanceTo(me)
        mob.fuse = Math.max(0,(mob.fuse ?? 0)+(far < 3 || mob.fuse > 0 && far <= 7 ? 1 : -1))
        if (mob.fuse < 30) continue
        delete bot.entities[mob.id]
        const force = Math.max(0,1-far/6)
        if (!force) continue
        bot.health = Math.max(0,bot.health-Math.floor((force*force+force)*21+1))
        bot.emit('health')
        if (!bot.health) { spec.died = true; bot.emit('death') }
        continue
      }
      if (!mob.bow && flat < 1.4 && Math.abs(way.y) < 1.5 && mob.wait <= 0) {
        mob.wait = 20
        // As in the game, a blow within half a second after another one that was as hard does nothing.
        if (clock-bitten < 10 && mob.hurts <= blow) continue
        bitten = clock; blow = mob.hurts
        if (mob.name === 'cave_spider') bot.entity.effects[poison] = {id:poison,amplifier:0,duration:140}
        bot.health = Math.max(0,bot.health-mob.hurts)
        bot.emit('health')
        if (!bot.health) { spec.died = true; bot.emit('death') }
      }
    }
  }

  const physics = Physics(data,{getBlock:read})
  let highest = bot.entity.position.y
  let open = true
  const embedded = () => {
    const {x,y,z} = bot.entity.position
    return [-.29,.29].some(a => [-.29,.29].some(b => [.01,1,1.79].some(h => {
      const block = read(new Vec3(x+a,y+h,z+b))
      return block?.boundingBox === 'block' && block.shapes.length === 1 && block.shapes[0].join() === '0,0,0,1,1,1'
    })))
  }
  const tick = () => {
    if (!open) return
    const before = bot.entity.position.clone(), free = !embedded()
    physics.simulatePlayer(new PlayerState(bot,controls),{getBlock:read}).apply(bot)
    // As in the game, more than three blocks down hurts, unless water breaks the fall.
    if (bot.entity.isInWater) highest = bot.entity.position.y
    else if (!bot.entity.onGround) highest = Math.max(highest,bot.entity.position.y)
    else { const deep = Math.ceil(highest-bot.entity.position.y-3-1e-6); highest = bot.entity.position.y; if (deep > 0) { spec.fell = (spec.fell ?? 0)+deep; hurt(deep) } }
    if (free && embedded()) {
      // Rounding in the physics can let him slip into a block. A server puts him back.
      bot.entity.position.update(before)
      bot.entity.velocity.set(0,0,0)
      bot.emit('forcedMove')
    }
    fall()
    slump()
    prowl()
    haunt()
    graze()
    if (!away) flood()
    ferry()
    bot.emit('physicsTick')
    for (const cell of hearths) cell.left()
    // With mobs about, thinking time costs game time: one tick per 10 ms, five times the real pace.
    if ((spec.mobs || spec.animals?.length) && bot.listenerCount('physicsTick') <= (spec.player ? 2 : 1)) return void setTimeout(tick,10)
    // Run fast while something is waiting for the game, otherwise idle.
    if (bot.listenerCount('physicsTick')) setImmediate(tick)
    else setTimeout(tick,1)
  }
  bot.quit = () => {
    open = false
    spec.start = bot.entity.position.toArray()
    spec.stock = Object.fromEntries(items().map(i => [i.name,i.count]))
    spec.armor = Object.fromEntries(Object.entries(armor).filter(([,at]) => slots[at]).map(([place,at]) => [place,slots[at].name]))
    spec.blocks = Object.fromEntries(home.changed)
    spec.away = away
    Object.assign(spec,{seed,food:bot.food,health:bot.health})
    spec.animals = Object.values(bot.entities).filter(e => e.name === 'sheep').map(e => ({at:e.position.toArray(),color:e.color}))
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
      if (!next || bot.entity.position.distanceTo(first) < (next.after ?? 0) || (spec.said?.length ?? 0) < (next.replies ?? 0) ||
        next.told && (spec.said ?? []).filter(line => line.includes(next.told[0])).length < next.told[1]) return
      if (waited++ < (next.wait ?? 0)) return
      waited = 0
      todo.shift()
      if (next.put) for (const [name,n] of Object.entries(next.put)) Object.values(spec.containers)[0][name] = (Object.values(spec.containers)[0][name] ?? 0)+n
      // The owner takes something out of a chest.
      for (const [at,items] of Object.entries(next.taken ?? {})) for (const [name,n] of Object.entries(items)) if (!(spec.containers[at][name] -= n)) delete spec.containers[at][name]
      // Into the deepest chest, which is the one in the mine.
      if (next.deep) {
        const at = Object.keys(spec.containers).sort((a,b) => a.split(',')[1]-b.split(',')[1])[0]
        for (const [name,n] of Object.entries(next.deep)) spec.containers[at][name] = (spec.containers[at][name] ?? 0)+n
      }
      // The owner puts a chest somewhere else.
      for (const [from,to] of Object.entries(next.moved ?? {})) {
        const at = s => new Vec3(...s.split(',').map(Number))
        spec.containers[to] = spec.containers[from]
        delete spec.containers[from]
        put(at(from),'air')
        put(at(to),'chest')
      }
      // Chests are blown up, with what was in them.
      for (const at of next.blown ?? []) { delete spec.containers[at]; put(new Vec3(...at.split(',').map(Number)),'air') }
      if (next.signs) nail(spec.signs = {...spec.signs,...next.signs})
      if (next.to) body.position = new Vec3(...next.to)
      if (next.gone) bot.players[name].entity = null
      for (const [spot,name] of Object.entries(next.lay ?? {})) put(new Vec3(...spot.split(',').map(Number)),name)
      if (next.storm !== undefined) Object.assign(bot,{isRaining:next.storm,thunderState:next.storm ? 1 : 0})
      if (next.storm === false) for (const e of Object.values(bot.entities)) if (e.name === 'phantom') delete bot.entities[e.id] // Daylight burns them.
      if (next.mob) conjure(next.mob)
      if (next.food) bot.food = next.food
      if (next.vanish) for (const e of Object.values(bot.entities)) if (e.name === next.vanish) delete bot.entities[e.id]
      if (next.night) bot.time.isDay = false
      if (next.time !== undefined) Object.assign(bot.time,{timeOfDay:next.time,isDay:next.time < 13000})
      if (next.say) bot._client.emit('playerChat',{sender:next.from ?? uuid,plainMessage:next.say})
    })
  }
  // Recipes of the server's own, in the form of the real packet.
  const slot = name => ({itemCount:1,itemId:data.itemsByName[name]?.id ?? 99999,addedComponentCount:0})
  const announced = (spec.recipes ?? []).map(({name='pack:own',width,cells,makes,made=1}) => ({name,type:'minecraft:crafting_'+(width ? 'shaped' : 'shapeless'),
    data:{gridWidth:width,ingredients:width ? [cells.map(c => c.map(slot))] : cells.map(c => c.map(slot)),result:{...slot(makes),itemCount:made}}}))
  spec.logins = (spec.logins ?? 0)+1
  if (spec.away && beyond) { const at = bot.entity.position.clone(), left = spec.left; cross(beyond); spec.left = left; spec.trips--; bot.entity.position.update(at); held_up = false }
  setImmediate(() => { if (spec.recipes) bot._client.emit('declare_recipes',{recipes:announced}); bot.emit('login'); if (!spec.dead) bot.emit('spawn'); else { bot.health = 0; bot.emit('death') }; tick() })
  // As in the game, whoever signs in dead has to get up first, and has nothing left.
  bot.respawn = () => { spec.dead = false; bot.health = 20; setImmediate(() => bot.emit('spawn')) }
  return bot
}

// The same way out as the real bridge. A test may also take the world by itself.
if (require.main !== module) module.exports = {createBot,spec}
else {
  const {report, quiet} = require('./report.cjs')
  quiet()
  scoutStream(createBot,report,() => process.exit(0),process.argv[3] === '--live' ? 'live' : true)
    .catch(() => process.exit(2))
}
