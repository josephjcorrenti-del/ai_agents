'use strict'
const {checkApproach} = require('./approach.cjs')
const {stations,place,reclaim,freeSpot,lots,joins} = require('./station.cjs')
const {craft,matches} = require('./craft.cjs')
const {harvest,dropsNearby} = require('./harvest.cjs')
const {resources} = require('./resources.cjs')
const {elevation} = require('./elevation.cjs')
const {navigate,center} = require('./navigate.cjs')
const {ears,say} = require('./listen.cjs')
const {safeGround} = require('./ground.cjs')
const {survey} = require('./survey.cjs')
const knowledge = require('./knowledge.cjs')
const {measure} = require('./closet.cjs')
const {pass} = require('./door.cjs')
const fs = require('node:fs')
const {Vec3} = require('vec3')
const {prompt} = require('./prompt.cjs')
const {atlas} = require('./atlas.cjs')
const {smelt,stoke} = require('./smelt.cjs')
const {trim} = require('./trim.cjs')
const {glide} = require('./glide.cjs')
const {swim,cross,afloat} = require('./swim.cjs')
const {seek} = require('./seek.cjs')
const {fields,tend} = require('./crops.cjs')
const {wild, forage} = require('./forage.cjs')
const {cookbook, mend} = require('./cookbook.cjs')
const {herd,strike,shake} = require('./hunt.cjs')
const {containers,take,eat,store,withdraw,look,unplace} = require('./food.cjs')
const {labels,boards,post} = require('./signs.cjs')
const {watch,fight} = require('./danger.cjs')
const {sealed,spots,burrow,emerge,evening,storm} = require('./shelter.cjs')
const hut = require('./hut.cjs')
const {gentle, shutWindow} = require('./gentle.cjs')
const {rest} = require('./bed.cjs')
const {alight,perched} = require('./alight.cjs')
const {climb} = require('./pit.cjs')
const {descend,pick} = require('./descend.cjs')
const {grove,plant,fell} = require('./grove.cjs')
const {beds,lay} = require('./plot.cjs')
const {prospect,tread,delve,plug,torch,shed,buried,unbury} = require('./mine.cjs')
const {wear} = require('./wear.cjs')
const lava = require('./lava.cjs')
const portal = require('./portal.cjs')
const nether = require('./nether.cjs')
const {walk, routeReport} = require('./walk.cjs')

function snapshot(bot) {
  const {x, y, z} = bot.entity.position
  if (![x, y, z, bot.health, bot.food].every(Number.isFinite)) throw Error('missing-state')
  const poisoned = bot.entity.effects?.[bot.registry?.effectsByName?.Poison?.id] !== undefined
  return {position: [x, y, z], health: bot.health, hunger: bot.food, poisoned, worn: (bot.inventory.slots ?? []).slice(5,9).filter(Boolean).map(i => i.name),
    room: bot.inventory.emptySlotCount?.(), inventory: bot.inventory.items().map(({name, count}) => ({name, count}))}
}

// Never forward raw errors, authentication URLs or response bodies.
function clientFault(error,stage) {
  const codes = ['ECONNRESET','ECONNREFUSED','ETIMEDOUT','EAI_AGAIN','ENOTFOUND',
    'EHOSTUNREACH','ENETUNREACH','EPIPE','UND_ERR_CONNECT_TIMEOUT','UND_ERR_SOCKET']
  const code = [error?.code,error?.cause?.code].find(c=>codes.includes(c))
  const status = error?.response?.status ?? error?.statusCode ?? error?.status
  const http = [400,401,403,404,408,409,429,500,502,503,504].includes(status)
  return {failure:'client-error',stage,kind:http ? 'http-'+status : code || 'unknown'}
}

// Refusals that leave the player standing safely. A live session reports them and stays online.
const soft = ['terrain-obstruction','daylight-required','unsafe-ledge','unstable-start','start-mismatch','route-changed','stalled','outside-tolerance','interrupted','survival-stop',
  'health-dropped','server-correction','walk-timeout',
  'placement-blocked-preconditions','placement-blocked-inventory','placement-blocked-aim', // Before anything was placed.
  'shelter-blocked','chest-changed','chest-private','chest-blocked','door-blocked','door-changed','furnace-busy','target-lost','swim-failed','no-water-route','eat-blocked',
  'pickup-unconfirmed','harvest-precondition','no-sight','unsafe-target','unsafe-neighbor','creeper-outside']
const talk = ['listen','say','survey','inspect','resources','recipes','settings'] // These change nothing in the world.
const light = ['listen','say','recipes','settings','survey','alight','navigate','glide','tread','up','down'] // No inventory change to wait for.

function session(request, createBot, send, exit, nextScout, mode=false) {
  const live = mode === 'live', work = mode === true || live
  let ear, guard, chart, settled = false
  const {config} = request
  const controller = new AbortController()
  const ui = prompt(config.auth_ui, fail)
  let verified = false
  let stage = "before-login"
  let closing = false
  let result
  let bot
  let deadline
  // Under sand or gravel he has seconds. It does not wait for the end of what he is doing.
  let rescue = null
  const freed = () => rescue ??= unbury(bot,controller.signal).catch(() => 0).finally(() => { rescue = null })
  function arm(ms, reason) {
    clearTimeout(deadline)
    deadline = setTimeout(() => fail(reason), ms)
  }
  function finish() {
    clearTimeout(deadline)
    ui.close()
    controller.abort()
    send({event: 'end', result: result || {failure: 'early-disconnect'},
      peak_rss_kib: process.resourceUsage().maxRSS, elapsed_ms: Math.round(process.uptime() * 1000)})
    exit()
  }
  function stop() {
    if (closing) return
    closing = true
    ui.close()
    controller.abort()
    clearTimeout(deadline)
    if (!bot || !verified) return finish()
    bot.clearControlStates()
    deadline = setTimeout(() => { result = {failure: 'close-timeout'}; finish() }, 4000)
    bot.quit()
  }
  function fail(failure) {
    result = {failure, ...(failure.endsWith('timeout') ? {stage} : {})}
    stop()
  }
  async function spawned() {
    const {action,direction,blocks} = request
    stage = "spawn"
    if (!verified) return fail('unverified')
    arm(30000, 'world-timeout')
    // Survival moves need danger that the adapter has seen for itself.
    const urgent = () => live && request.plan?.danger === true && guard.threatened()
    // Digging in is allowed without an order, but only when it really is evening.
    const housing = () => live && (request.action === 'emerge' || evening(bot) && request.plan?.shelter === true)
    const own = () => urgent() || housing()
    try {
      await bot.waitForChunksToLoad()
      await bot.waitForTicks(live && settled && light.includes(action) ? 2 : 10)
      settled = true
      if (closing) return
      stage = 'action'
      gentle(bot)
      if (live) await freed()
      if (live && shutWindow(bot)) await bot.waitForTicks(2)
      const moving = ['navigate','up','down','swim'].includes(action)
      if ((mode === true || (live && !talk.includes(action) && action !== 'eat' && action !== 'tread' && !own() && !nether.abroad(bot))) && // Whoever is hurt in a mine still has to get out.
          // Hunger does not stop a walk to food. Low health still does.
          (bot.health < 10 || (bot.food < 8 && !(live && request.plan?.forFood === true && [...light,'take','pass'].includes(action))))) return await refuse('survival-stop')
      send({event: 'ready', dimension: bot.game?.dimension, state: snapshot(bot), routes: routeReport(bot)})
      // Eating uses only what the player carries, so it needs no order.
      if (live && !talk.includes(action) && action !== 'eat') {
        if (!own() && !nether.abroad(bot)) ear.spend() // Over there he always has to be able to come home.
        if (moving && action !== 'navigate') {
          if (ear.waiting() && !own()) return await refuse('interrupted')
          await center(bot,controller.signal)
        }
      }
      if (request.plan?.logPosition) {
        await checkApproach(bot, request.plan)
        if (closing) return
      }
      if (action === 'place') {
        await place(bot,request.plan,controller.signal,matches)
        result = {state:snapshot(bot), ...stations(bot)}
      } else if (action === 'reclaim' && work) {
        await reclaim(bot,request.plan,controller.signal,matches)
        result = {removed:true, state:snapshot(bot)}
      } else if (action === 'craft') {
        if (request.plan?.times > 1) arm(90000,'action-timeout')
        await craft(bot, request.plan, controller.signal)
        if (closing) return
        result = {state: snapshot(bot)}
      } else if (action === 'excavate' && work) {
        arm(120000, 'excavation-timeout')
        if (live) await center(bot,controller.signal) // From near the edge the first step down fails.
        result = {excavation: await require('./excavate.cjs').excavate(bot,request.plan,controller.signal), state:snapshot(bot)}
      } else if (action === 'harvest') {
        const pickup = await harvest(bot, request.plan, controller.signal)
        if (closing) return
        result = {pickup, target: request.plan.target, state: snapshot(bot)}
      } else if (action === 'confirm-harvest') {
        const target = bot.entity.position.clone()
        target.set(...request.plan.target)
        result = {tools: require('./mining.cjs').tools(bot), removed: bot.blockAt(target, false)?.name === 'air'}
        if (request.plan.ground) {
          result.safe = safeGround(bot, target, true)
          result.survey = survey(bot)
        }
      } else if (action === 'up' || action === 'down') {
        if (request.plan?.daylightOnly && bot.time?.isDay !== true) return await refuse('daylight-required')
        if (nextScout && request.plan?.start) {
          const start = bot.entity.position.floored()
          if (bot.game.dimension !== 'overworld' || !start.equals(start.clone().set(...request.plan.start))) return await refuse('start-mismatch')
          if (bot.entity.position.distanceTo(start.offset(.5,0,.5)) > require('./elevation.cjs').scoutTolerance) return await refuse('unstable-start')
          if (bot.health < request.plan.minimumHealth) return fail('health-dropped')
        }
        const movement = await elevation(bot, action, direction, controller.signal, !!nextScout, live ? request.plan?.depth ?? 1 : 1, live ? 3 : 6)
        if (closing) return
        result = {movement, state: snapshot(bot)}
      } else if (action === 'navigate') {
        if (request.plan.daylightOnly && bot.time?.isDay !== true) return await refuse('daylight-required')
        const movement = await navigate(bot, {...request.plan, extended: work && request.plan.extended === true, hurry: urgent()}, controller.signal, live && !own() ? ear.waiting : undefined)
        if (closing) return
        if (movement.obstructed) {
          bot.clearControlStates()
          result = {failure: 'terrain-obstruction', completed: movement.steps, blocker: movement.blocker,
            state: snapshot(bot), survey: survey(bot)}
        } else result = {movement, state: snapshot(bot)}
      } else if (action === 'resources') {
        result = resources(bot,request.plan?.sweep)
        result.chunkSurvey = require('./survey.cjs').chunkSurvey(bot)
        if (request.plan?.sweep) {
          const initial = bot.entity.yaw
          if (!result.vision) throw Error("missing-state")
          const hits = new Map()
          for (let turn=0; turn<4; turn++) {
            controller.signal.throwIfAborted()
            if (turn) await bot.look(initial + turn*Math.PI/2,0,true)
            const view = turn ? require('./vision.cjs').vision(bot,64) : result.vision
            for (const hit of view.hits) hits.set(hit.position.join(),hit)
            if (view.incomplete) result.vision.incomplete = true
          }
          await bot.look(initial,0,true)
          result.vision.hits = [...hits.values()]
          result.vision.sweep = true
        }
        if (request.plan?.stand) result.confirmedLog = true
        if (live && request.plan?.seek !== undefined) result.seen = seek(bot,request.plan.seek)
      } else if (action === 'survey') {
        result = {survey: survey(bot), chunkSurvey: require('./survey.cjs').chunkSurvey(bot)}
        if (live) Object.assign(result,{speaker:ear.locate(), containers:containers(bot), labels:labels(bot), boards:boards(bot), joins:joins(bot,containers(bot)), animals:herd(bot), site:freeSpot(bot), afloat:afloat(bot), perched:perched(bot), atlas:chart(Math.min(6,Math.max(2,Math.floor(request.plan?.view) || 2))), threats:guard.nearby(4), spots:evening(bot) ? spots(bot) : [], huts:evening(bot) ? hut.huts(bot) : [], ...(request.plan?.fields === true ? fields(bot) : {}), ...(request.plan?.beds === true ? {beds:beds(bot)} : {}), ...(request.plan?.lots === true ? {lots:lots(bot)} : {}), ...(request.plan?.closet ? {closet:measure(bot,request.plan.closet)} : {}), ...(request.plan?.trees === true ? {grove:grove(bot)} : {}), ...(request.plan?.mine === true ? {mine:{...prospect(bot),foes:guard.nearby(0,24)}} : {}), ...(request.plan?.lava === true ? {lava:lava.works(bot)} : {}), ...(request.plan?.portals === true ? {portals:portal.spots(bot)} : {}), ...(request.plan?.forage ? wild(bot,request.plan.forage) : {})})
      } else if (action === 'take' && live) {
        const report = {}, taken = await take(bot,request.plan,controller.signal,report)
        result = {taken, ...report, state: snapshot(bot)}
      } else if (action === 'alight' && live) {
        result = {alighted:await alight(bot,controller.signal), state:snapshot(bot)}
      } else if (action === 'climb' && live) {
        if (bot.time?.isDay !== true) return await refuse('daylight-required')
        arm(90000,'action-timeout')
        const freed = await pick(bot,controller.signal)
        result = {climbed:freed ? 0 : await descend(bot,controller.signal) ?? await climb(bot,controller.signal), freed, state:snapshot(bot)}
      } else if (action === 'burrow' && live) {
        if (!housing()) return await refuse('interrupted')
        arm(60000,'action-timeout')
        await center(bot,controller.signal)
        if (request.plan?.hut === true) {
          const shell = []
          let failure = null
          try { await hut.shut(bot,controller.signal,shell) } catch (error) { if (!soft.includes(error.message)) throw error; failure = error.message }
          // Also when it did not work: what he placed has to be taken away again.
          result = {depth:0, shell, sealed:sealed(bot), state:snapshot(bot), ...(failure ? {failure} : {})}
        } else result = {depth:await burrow(bot,controller.signal), sealed:sealed(bot), state:snapshot(bot)}
      } else if (action === 'rest' && live) {
        if (!housing()) return await refuse('interrupted')
        arm(120000,'action-timeout')
        await center(bot,controller.signal)
        result = {rest:await rest(bot,controller.signal,() => guard.nearby().length > 0), state:snapshot(bot)}
      } else if (action === 'emerge' && live) {
        arm(60000,'action-timeout')
        await center(bot,controller.signal)
        if (guard.lurking()) return await refuse('creeper-outside') // It would blow up as soon as it sees him.
        const shell = request.plan?.shell ? await hut.open(bot,request.plan.shell,controller.signal,() => guard.threatened()) : []
        const climbed = request.plan?.shell && !hut.inside(bot) ? 0 : await emerge(bot,controller.signal)
        result = {climbed, shell, sealed:sealed(bot), state:snapshot(bot)}
      } else if (action === 'fight' && live) {
        if (!urgent()) return await refuse('interrupted')
        const fought = await fight(bot,request.plan,controller.signal)
        result = {fought, state: snapshot(bot)}
      } else if (action === 'store' && live) {
        const report = {}, stored = await store(bot,request.plan,controller.signal,report)
        result = {stored, ...report, state: snapshot(bot)}
      } else if (action === 'withdraw' && live) {
        const report = {}, withdrawn = await withdraw(bot,request.plan,controller.signal,report)
        result = {withdrawn, ...report, state: snapshot(bot)}
      } else if (action === 'look' && live) {
        const report = {}
        await look(bot,request.plan,controller.signal,report)
        result = {...report, state: snapshot(bot)}
      } else if (action === 'post' && live) {
        result = {posted:await post(bot,request.plan,controller.signal), state: snapshot(bot)}
      } else if (action === 'unplace' && live) {
        arm(30000,'action-timeout')
        result = {removed:await unplace(bot,request.plan,controller.signal), state: snapshot(bot)}
      } else if (action === 'smelt' && live) {
        arm(Math.min(8,request.plan?.quantity || 1)*12000+40000,'action-timeout')
        await smelt(bot,request.plan,controller.signal,() => guard.threatened())
        result = {state: snapshot(bot)}
      } else if (action === 'shake' && live) {
        const shaken = await shake(bot,request.plan,controller.signal,() => ear.waiting() || guard.threatened())
        result = {...shaken, state: snapshot(bot)}
      } else if (action === 'tend' && live) {
        if (bot.time?.isDay !== true) return await refuse('daylight-required')
        arm(60000,'action-timeout')
        const tended = await tend(bot,request.plan,controller.signal,() => ear.waiting() || guard.threatened())
        result = {tended, state: snapshot(bot)}
      } else if (action === 'lay' && live) {
        if (bot.time?.isDay !== true) return await refuse('daylight-required')
        arm(60000,'action-timeout')
        result = {laid:await lay(bot,request.plan,controller.signal,() => ear.waiting() || guard.threatened()), state: snapshot(bot)}
      } else if (action === 'fell' && live) {
        if (bot.time?.isDay !== true) return await refuse('daylight-required')
        arm(90000,'action-timeout')
        result = {felled:await fell(bot,request.plan,controller.signal,() => ear.waiting() || guard.threatened()), state: snapshot(bot)}
      } else if (action === 'plant' && live) {
        if (bot.time?.isDay !== true) return await refuse('daylight-required')
        result = {planted:await plant(bot,request.plan,controller.signal), state: snapshot(bot)}
      } else if (action === 'tread' && live) {
        arm(60000,'action-timeout')
        result = {trod:await tread(bot,request.plan,controller.signal,() => request.plan?.danger !== true && ear.waiting(),
          // On a charge he walks up to the monster, until it is within reach.
          next => next && guard.nearby().some(m => m.distance <= (request.plan?.charge === true ? 2.5 : 6) && Math.hypot(...m.position.map((v,k) => v-next[k]-(k === 1 ? 0 : .5))) < m.distance-.3)), state: snapshot(bot)}
      } else if (action === 'delve' && live) {
        arm(90000,'action-timeout')
        result = {delved:await delve(bot,request.plan,controller.signal,() => ear.waiting() || guard.nearby().length > 0), state: snapshot(bot)}
      } else if (action === 'quench' && live) {
        if (bot.time?.isDay !== true) return await refuse('daylight-required')
        arm(90000,'action-timeout')
        result = {quenched:await lava.quench(bot,request.plan,controller.signal), state: snapshot(bot)}
      } else if (action === 'chip' && live) {
        arm(60000,'action-timeout')
        result = {chipped:await lava.chip(bot,request.plan,controller.signal), state: snapshot(bot)}
      } else if (action === 'frame' && live) {
        if (bot.time?.isDay !== true) return await refuse('daylight-required')
        arm(90000,'action-timeout')
        result = {framed:await portal.build(bot,request.plan,controller.signal,() => ear.waiting() || guard.threatened()), state: snapshot(bot)}
      } else if (action === 'light' && live) {
        result = {lighted:await portal.light(bot,request.plan,controller.signal), state: snapshot(bot)}
      } else if (action === 'spy' && live) {
        result = {spied:{...nether.scout(bot,request.plan),gate:nether.arch(bot)}, state: snapshot(bot)}
      } else if (action === 'bore' && live) {
        arm(75000,'action-timeout')
        const press = request.plan?.press === true // On the way out he does not stop for what is after him.
        result = {bored:await nether.bore(bot,request.plan,controller.signal,() => !press && (ear.waiting() || guard.nearby().length > 0)), state: snapshot(bot)}
      } else if (action === 'pluck' && live) {
        result = {plucked:await nether.pluck(bot,request.plan,controller.signal), state: snapshot(bot)}
      } else if (action === 'through' && live) {
        arm(100000,'action-timeout') // The server may have to make that part of the other world first.
        result = {passed:await nether.pass(bot,request.plan,controller.signal)}
        result.state = snapshot(bot)
      } else if (action === 'stoke' && live) {
        result = {stoked:await stoke(bot,request.plan,controller.signal), state: snapshot(bot)}
      } else if (action === 'plug' && live) {
        result = {plugged:await plug(bot,request.plan,controller.signal), state: snapshot(bot)}
      } else if (action === 'torch' && live) {
        result = {placed:await torch(bot,controller.signal), state: snapshot(bot)}
      } else if (action === 'wear' && live) {
        result = {worn:await wear(bot,controller.signal,request.plan?.gold === true), state: snapshot(bot)}
      } else if (action === 'shed' && live) {
        result = {shed:await shed(bot,request.plan,controller.signal), state: snapshot(bot)}
      } else if (action === 'forage' && live) {
        if (bot.time?.isDay !== true) return await refuse('daylight-required')
        arm(60000,'action-timeout')
        const foraged = await forage(bot,request.plan,controller.signal,() => ear.waiting() || guard.threatened())
        result = {foraged, state: snapshot(bot)}
      } else if (action === 'recipes' && live) {
        result = {...bot.cookbook.report(request.plan?.start), state: snapshot(bot)}
      } else if (action === 'pass' && live) {
        result = {passed:await pass(bot,request.plan,controller.signal), state: snapshot(bot)}
      } else if (action === 'settings' && live) {
        // The knowledge files have changed. What does not hold up is refused, and the old settings stay.
        let reloaded = true
        try { knowledge.use(request.config.version === undefined ? {} : {version: request.config.version}) } catch { reloaded = false }
        result = {reloaded, state: snapshot(bot)}
      } else if (action === 'trim' && live) {
        const trimmed = await trim(bot,request.plan,controller.signal)
        result = {...trimmed, state: snapshot(bot)}
      } else if (action === 'swim' && live) {
        if (request.plan?.daylightOnly && bot.time?.isDay !== true) return await refuse('daylight-required')
        if (bot.game.dimension !== 'overworld' || !request.plan?.ashore && !bot.entity.position.floored().equals(new Vec3(...request.plan.start))) return await refuse('start-mismatch')
        const movement = await swim(bot,{...request.plan,direction},controller.signal)
        result = {movement, state: snapshot(bot)}
      } else if (action === 'glide' && live) {
        if (request.plan?.daylightOnly && bot.time?.isDay !== true) return await refuse('daylight-required')
        if (bot.game.dimension !== 'overworld') return await refuse('start-mismatch')
        if (bot.health < request.plan?.minimumHealth) return fail('health-dropped')
        arm(60000,'action-timeout')
        const movement = await glide(bot,request.plan,controller.signal,() => !own() && ear.waiting())
        result = {movement, state: snapshot(bot)}
      } else if (action === 'cross' && live) {
        // Out on the water, neither chat nor a mob on the shore may leave him drifting. Python listens between legs.
        if (request.plan?.daylightOnly && bot.time?.isDay !== true) return await refuse('daylight-required')
        if (bot.game.dimension !== 'overworld') return await refuse('start-mismatch')
        arm(60000,'action-timeout')
        const movement = await cross(bot,request.plan,controller.signal)
        result = {movement, state: snapshot(bot)}
      } else if (action === 'strike' && live) {
        const struck = await strike(bot,request.plan,controller.signal,() => ear.waiting() || guard.threatened())
        result = {struck, state: snapshot(bot)}
      } else if (action === 'eat' && live) {
        const ate = await eat(bot,request.plan,controller.signal)
        result = {ate, state: snapshot(bot)}
      } else if (action === 'listen' && live) {
        const seconds = request.plan?.seconds
        arm(45000,'planner-timeout')
        const heard = await ear.listen(seconds,controller.signal,request.plan.typed===true)
        const granted = [true,'own'].includes(request.plan.resume) ? ear.renew(request.plan.resume === 'own') : undefined
        if (closing) return
        result = {heard, granted, speaker: ear.locate(request.plan.sight), state: snapshot(bot)}
      } else if (action === 'say' && live) {
        say(bot,request.plan?.text)
        result = {said: true}
      } else if (action === 'inspect') {
        result = {inspected: true}
        if (request.plan?.facilities) {
          Object.assign(result,stations(bot,request.plan.facilities),{daylight:bot.time?.isDay === true, tools:require('./mining.cjs').tools(bot), drops:dropsNearby(bot)})
          if (result.drops.length || (!result.spot && !result.table?.reachable)) result.survey = survey(bot)
          if (work && !result.spot && !result.table?.reachable) {
            const path=require('./excavate.cjs').ascent(bot,bot.entity.position.floored())
            if (path?.length) result.recoveryAvailable=true
          }
        }
      } else if (action === 'walk') {
        const movement = await walk(bot, direction, blocks, controller.signal)
        if (closing) return
        result = {movement, state: snapshot(bot)}
      } else return fail('invalid-command')
      await advance()
    } catch (error) {
      if (live && !closing && soft.includes(error.message)) {
        try { return await refuse(error.message) } catch { return fail('world-error') }
      }
      const known = ['tool-changed','station-changed','placement-blocked','placement-blocked-preconditions','placement-blocked-inventory','placement-blocked-aim','placement-blocked-cursor','placement-blocked-preconditions','placement-blocked-inventory','placement-blocked-aim','placement-blocked-cursor','placement-unconfirmed','wrong-window','craft-input-mismatch','craft-output-mismatch','recipe-unavailable','craft-blocked','craft-unconfirmed','daylight-required','log-changed','harvest-precondition','unsafe-target','unsafe-neighbor','no-sight',
        'pickup-unconfirmed','harvest-interrupted','block-not-removed','health-dropped', 'stalled', 'trial-failed', 'unstable-start','no-clear-route','route-changed','outside-tolerance',
        'excavation-precondition','excavation-interrupted','excavation-target-changed','excavation-tool-unavailable','excavation-not-visible','excavation-cut-unconfirmed','excavation-return-unconfirmed','walk-timeout','server-correction','missing-state','start-mismatch','unsafe-ledge','invalid-command']
      if (!closing) fail((known.includes(error.message) || error.message.startsWith('placement-blocked-cursor-')) ? error.message : 'world-error')
    }
  }
  // Report a refusal. Only a live session continues after one.
  async function refuse(failure) {
    if (!live) return fail(failure)
    result = {failure, state: snapshot(bot)}
    return advance()
  }
  async function advance() {
      if (closing) return
      if (nextScout && (!result.failure || (live && soft.includes(result.failure)))) {
        bot.clearControlStates()
        if (live && afloat(bot)) bot.setControlState('jump',true) // Keep his head above water while the planner thinks.
        arm(10000, 'planner-timeout')
        const {rss,heapUsed} = process.memoryUsage()
        send({event:'step',result,...(live ? {waiting:ear.waiting(),threats:guard.nearby(),sealed:sealed(bot),time:bot.time?.timeOfDay ?? 0,storm:storm(bot)} : {}),rss_kib:Math.round(rss/1024),heap_kib:Math.round(heapUsed/1024),peak_rss_kib:process.resourceUsage().maxRSS,
          elapsed_ms:Math.round(process.uptime()*1000)})
        result = {closed:true}
        const next = await nextScout()
        if (closing) return
        if (next) {
          request = next
          return spawned()
        }
      }
      stop()
  }
  process.once('SIGINT', () => fail('cancelled'))
  process.once('SIGTERM', () => fail('cancelled'))
  try { knowledge.use(config.version === undefined ? {} : {version: config.version}) }
  catch { fail('knowledge-invalid'); return }
  arm(25000, 'login-timeout')
  mend(config.version)
  bot = createBot({host: config.host, port: config.port, version: config.version,
    username: config.username, auth: 'microsoft', profilesFolder: process.argv[2],
    onMsaCode: data => { stage = 'device-code'; arm(360000, 'device-code-timeout'); ui.show(data) }, respawn: false, hideErrors: true})
  require('./scouting.cjs').trackBiomes(bot)
  if (live) {
    cookbook(bot)
    ear = ears(bot,request.speaker)
    nextScout.closed(() => ear.close())
    nextScout.nudged(() => ear.nudge())
    chart = atlas(bot)
    bot.on('blockUpdate',(_,now) => { if (!closing && verified && settled && now?.position && buried(bot)) freed() })
    guard = watch(bot,request.wary,ear.nudge,() => {
      if (closing) return
      try { const at = bot.entity.position.floored(); say(bot,request.farewell.replace(/\{([xyz])\}/g,(_,axis) => at[axis])) } catch { /* Leaving matters more than saying so. */ }
      fail('last-resort')
    })
  }
  bot.once('login', () => {
    ui.close()
    if (bot.username.toLowerCase() !== config.username.toLowerCase()) return fail('wrong-profile')
    verified = true
    stage = "login"
    arm(30000, 'spawn-timeout')
    send({event: 'login'})
  })
  bot.once('spawn', spawned)
  // Whoever died in an earlier session is still dead when he signs in again. Then he gets up first. A death in this session ends it.
  let revived = false
  bot.on('death', () => {
    if (live && request.revive === true && !revived && stage === 'login') { revived = true; return bot.respawn() }
    fail('death')
  })
  bot.once('kicked', () => fail('kicked'))
  bot.on('error', error => {
    if (closing) return
    result = clientFault(error,stage)
    stop()
  })
  bot.once('end', finish)
}

async function scoutStream(createBot,send,exit, mode=false) {
  const work = mode === true, live = mode === 'live'
  const lines = require('node:readline').createInterface({input:process.stdin,crlfDelay:Infinity})
  const stream = lines[Symbol.asyncIterator]()
  let count = 0
  let scope, ended = false, onEnd = () => {}, onNudge = () => {}
  // Read out of turn, so a typed order reaches a walk in progress.
  const nudge = '{"v":1,"action":"nudge"}'
  if (live) lines.on('line',line => { if (line === nudge) onNudge() })
  lines.on('close',() => { ended = true; onEnd() })
  async function next() {
    let value, done
    do { ({value,done} = await stream.next()) } while (live && value === nudge)
    if (done) return null
    const req = JSON.parse(value)
    const scan = req.action==='resources' && req.plan?.sweep===true
    const walk = req.action==='navigate' && Array.isArray(req.plan?.path) && req.plan.path.length<=6
    const ledge = ['up','down'].includes(req.action) && Array.isArray(req.plan?.start) &&
      req.plan.start.length===3 && req.plan.start.every(Number.isSafeInteger) &&
      ['north','south','east','west'].includes(req.direction)
    const move = (walk || ledge) && req.plan.daylightOnly===true && Number.isFinite(req.plan.minimumHealth)
    if (live) {
      const identity = JSON.stringify([req.config,req.speaker,req.wary,req.farewell])
      if (req.v!==1 || (scope && scope!==identity) ||
          ![...talk,'take','store','withdraw','look','unplace','post','pass','strike','swim','cross','glide','trim','shake','tend','plant','fell','lay','quench','chip','frame','light','spy','bore','pluck','through','tread','delve','plug','torch','wear','shed','stoke','forage','smelt','eat','fight','burrow','rest','emerge','alight','climb','navigate','up','down','craft','place','reclaim','harvest','confirm-harvest','excavate'].includes(req.action)) throw Error('invalid-command')
      scope = identity
    } else if (work) {
      const identity = JSON.stringify(req.config)
      if (req.v!==1 || ++count>300 || (scope && scope!==identity) ||
          !['inspect','resources','survey','navigate','up','down','craft','place','reclaim','harvest','confirm-harvest','excavate'].includes(req.action)) throw Error('invalid-command')
      scope = identity
    } else if (req.v!==1 || ++count>25 || (count%2 ? !scan : !move)) throw Error('invalid-command')
    return req
  }
  // Closed input ends a live session at the next safe stop.
  next.closed = callback => { onEnd = callback; if (ended) callback() }
  next.nudged = callback => { onNudge = callback }
  const first = await next()
  if (!first) return exit()
  session(first,createBot,send,exit,next,mode)
}

if (require.main === module) {
  // Reserve stdout for whitelisted events. Never pass library console messages to Python.
  const {report: send, quiet} = require('./report.cjs')
  quiet()
  if (!process.argv[2]) process.exit(2)
  if (['--scout','--work','--live'].includes(process.argv[3])) {
    return scoutStream(require('mineflayer').createBot,send,()=>process.exit(0),process.argv[3]==='--live' ? 'live' : process.argv[3]==='--work')
      .catch(()=>process.exit(2))
  }
  const input = fs.readFileSync(0, 'utf8')
  const request = JSON.parse(input)
  if (request.v !== 1 || !['place','craft','harvest','confirm-harvest','inspect','survey','resources','walk','navigate','up','down'].includes(request.action)) process.exit(2)
  session(request, require('mineflayer').createBot, send, () => process.exit(0))
}
module.exports = {snapshot, session, clientFault, scoutStream}
