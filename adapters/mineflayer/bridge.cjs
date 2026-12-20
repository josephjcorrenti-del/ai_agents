'use strict'
const {checkApproach} = require('./approach.cjs')
const {craft} = require('./craft.cjs')
const {harvest} = require('./harvest.cjs')
const {resources} = require('./resources.cjs')
const {elevation} = require('./elevation.cjs')
const {navigate} = require('./navigate.cjs')
const {safeGround} = require('./ground.cjs')
const {survey} = require('./survey.cjs')
const fs = require('node:fs')
const {prompt} = require('./prompt.cjs')
const {walk, routeReport} = require('./walk.cjs')

function snapshot(bot) {
  const {x, y, z} = bot.entity.position
  if (![x, y, z, bot.health, bot.food].every(Number.isFinite)) throw Error('missing-state')
  return {position: [x, y, z], health: bot.health, hunger: bot.food,
    inventory: bot.inventory.items().map(({name, count}) => ({name, count}))}
}

function session(request, createBot, send, exit) {
  const {config, action, direction, blocks} = request
  const controller = new AbortController()
  const ui = prompt(config.auth_ui, fail)
  let verified = false
  let closing = false
  let result
  let bot
  let deadline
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
    result = {failure}
    stop()
  }
  async function spawned() {
    if (!verified) return fail('unverified')
    arm(30000, 'world-timeout')
    try {
      await bot.waitForChunksToLoad()
      await bot.waitForTicks(10)
      if (closing) return
      send({event: 'ready', dimension: bot.game?.dimension, state: snapshot(bot), routes: routeReport(bot)})
      if (request.plan?.logPosition) {
        await checkApproach(bot, request.plan)
        if (closing) return
      }
      if (action === 'craft') {
        await craft(bot, request.plan, controller.signal)
        if (closing) return
        result = {state: snapshot(bot)}
      } else if (action === 'harvest') {
        const pickup = await harvest(bot, request.plan, controller.signal)
        if (closing) return
        result = {pickup, target: request.plan.target, state: snapshot(bot)}
      } else if (action === 'confirm-harvest') {
        const target = bot.entity.position.clone()
        target.set(...request.plan.target)
        result = {removed: bot.blockAt(target, false)?.name === 'air'}
        if (request.plan.ground) {
          result.safe = safeGround(bot, target, true)
          result.survey = survey(bot)
        }
      } else if (action === 'up' || action === 'down') {
        const movement = await elevation(bot, action, direction, controller.signal)
        if (closing) return
        result = {movement, state: snapshot(bot)}
      } else if (action === 'navigate') {
        if (request.plan.daylightOnly && bot.time?.isDay !== true) return fail('daylight-required')
        const movement = await navigate(bot, request.plan, controller.signal)
        if (closing) return
        if (movement.obstructed) {
          bot.clearControlStates()
          result = {failure: 'terrain-obstruction', completed: movement.steps,
            state: snapshot(bot), survey: survey(bot)}
        } else result = {movement, state: snapshot(bot)}
      } else if (action === 'resources') {
        result = resources(bot)
        if (request.plan?.stand) result.confirmedLog = true
      } else if (action === 'survey') {
        result = {survey: survey(bot)}
      } else if (action === 'inspect') {
        result = {inspected: true}
      } else if (action === 'walk') {
        const movement = await walk(bot, direction, blocks, controller.signal)
        if (closing) return
        result = {movement, state: snapshot(bot)}
      } else return fail('invalid-command')
      stop()
    } catch (error) {
      const known = ['craft-input-mismatch','craft-output-mismatch','recipe-unavailable','craft-blocked','craft-unconfirmed','daylight-required','log-changed','harvest-precondition','unsafe-target','unsafe-neighbor','no-sight',
        'pickup-unconfirmed','harvest-interrupted','block-not-removed','health-dropped', 'stalled', 'trial-failed', 'unstable-start','no-clear-route','route-changed','outside-tolerance',
        'walk-timeout','server-correction','missing-state','start-mismatch','unsafe-ledge','invalid-command']
      if (!closing) fail(known.includes(error.message) ? error.message : 'world-error')
    }
  }
  process.once('SIGINT', () => fail('cancelled'))
  process.once('SIGTERM', () => fail('cancelled'))
  arm(360000, 'login-timeout')
  bot = createBot({host: config.host, port: config.port, version: config.version,
    username: config.username, auth: 'microsoft', profilesFolder: process.argv[2],
    onMsaCode: ui.show, respawn: false, hideErrors: true})
  bot.once('login', () => {
    ui.close()
    if (bot.username.toLowerCase() !== config.username.toLowerCase()) return fail('wrong-profile')
    verified = true
    arm(30000, 'spawn-timeout')
    send({event: 'login'})
  })
  bot.once('spawn', spawned)
  bot.once('death', () => fail('death'))
  bot.once('kicked', () => fail('kicked'))
  bot.on('error', () => fail('client-error'))
  bot.once('end', finish)
}

if (require.main === module) {
  // Reserve stdout for whitelisted events. Never pass library console messages to Python.
  const send = event => fs.writeSync(1, JSON.stringify({v: 1, ...event}) + '\n')
  process.stdout.write = () => true
  if (!process.argv[2]) process.exit(2)
  const input = fs.readFileSync(0, 'utf8')
  const request = JSON.parse(input)
  if (request.v !== 1 || !['craft','harvest','confirm-harvest','inspect','survey','resources','walk','navigate','up','down'].includes(request.action)) process.exit(2)
  session(request, require('mineflayer').createBot, send, () => process.exit(0))
}
module.exports = {snapshot, session}
