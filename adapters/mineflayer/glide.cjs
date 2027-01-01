'use strict'
// Cross ice, farmland and paths. On ice feet keep sliding there, so he steers by his speed: every tick he pushes towards the speed he wants.
const {Vec3} = require('vec3')
const {classify, sunken, stand} = require('./terrain.cjs')
const {is} = require('./knowledge.cjs')
const {bump} = require('./elevation.cjs')
const longest = 32

const icy = block => is('slippery',block) && block.boundingBox === 'block'
const firm = block => icy(block) || sunken(block) || classify(block,'floor') === 'clear'

// Room for the body on every block and between blocks of different height, and nothing harmful or deep beside the way.
// Returns how many blocks of the path are good.
function lane(bot, path) {
  const at = (p,dx,dy,dz) => bot.blockAt(p.offset(dx,dy,dz),false)
  const alone = (p,next) => {
    if (!firm(at(p,0,-1,0)) || [0,1].some(h => classify(at(p,0,h,0),'feet') === 'blocked')) return false
    // The small rise off a lowered block needs a third free block over the next one, unless something hangs over him already.
    if (next?.y === p.y && sunken(at(p,0,-1,0)) && !sunken(at(next,0,-1,0)) &&
        at(next,0,2,0)?.boundingBox === 'block' && at(p,0,2,0)?.boundingBox !== 'block') return false
    if (next && next.y !== p.y) {
      if (next.y < p.y && is('trampled',at(next,0,-1,0))) return false // A fall would ruin it.
      const low = next.y > p.y ? p : next, rising = next.y > p.y
      if (classify(at(low,0,2,0),'feet') === 'blocked') return false
      if (rising && [p,next].some(q => { const b = bot.blockAt(new Vec3(q.x,p.y+3,q.z),false); return classify(b,'feet') === 'blocked' && !bump(b) })) return false
    }
    for (const [dx,dz] of [[1,0],[-1,0],[0,1],[0,-1]]) {
      // Down to the first ground that holds him. What lies under that does no harm.
      for (const h of [1,0,-1,-2,-3]) {
        const b = at(p,dx,h,dz)
        if (is('hazard',b)) return false
        if (h < 1 && firm(b)) break
      }
      if (![-3,-2,-1,0].some(h => { const b = at(p,dx,h-1,dz); return b && classify(b,'feet') !== 'clear' }) && !(at(p,dx,0,dz)?.boundingBox === 'block')) return false
    }
    return true
  }
  let good = 0
  while (good < path.length && alone(path[good],null) && (!good || alone(path[good-1],path[good]))) good++
  return good
}

// On the run a blow does not stop him. He also runs where the way is straight, and may begin beside it, where a blow has pushed him.
// `watch` is asked every tick about the next blocks of the way, and may throw.
async function glide(bot, plan, signal, waiting=() => false, watch=null) {
  const good = Array.isArray(plan.path) && plan.path.length >= 2 && plan.path.length <= longest+1 &&
    plan.path.every(p => Array.isArray(p) && p.length === 3 && p.every(Number.isSafeInteger))
  if (!good) throw Error('invalid-command')
  let path = plan.path.map(p => new Vec3(...p)), health = bot.health
  if (path.some((p,i) => i && (Math.abs(p.x-path[i-1].x)+Math.abs(p.z-path[i-1].z) !== 1 || Math.abs(p.y-path[i-1].y) > 1))) throw Error('invalid-command')
  const run = plan.run === true, off = q => Math.hypot(q.x+.5-bot.entity.position.x,q.z+.5-bot.entity.position.z)
  let begin = path.findIndex(p => p.equals(stand(bot)))
  if (run && begin < 0) begin = path.findIndex(p => p.y === stand(bot).y && off(p) <= .9)
  if (begin < 0) throw Error('start-mismatch')
  if (!bot.entity.onGround) throw Error('unstable-start')
  // As far as it is good. What stopped him is refused the next time, and the planner looks for another way.
  path = path.slice(0,Math.max(begin+1,lane(bot,path)))
  if (path.length < begin+2) throw Error('unsafe-ledge')
  const top = path.map(p => p.y - (sunken(bot.blockAt(p.offset(0,-1,0),false)) ? 1/16 : 0))
  const level = n => Math.abs(bot.entity.position.y-top[n]) < .001
  let next = Math.min(begin+1,path.length-1), calm = 0, still = 0, corrected = false, halt = false
  const pushed = () => { corrected = true }
  bot.on('forcedMove',pushed)
  try {
    for (let tick=0;tick<80+path.length*20;tick++) {
      watch?.(path.slice(next,next+3))
      signal.throwIfAborted()
      if (!run && bot.health < health) throw Error('health-dropped')
      if (corrected) throw Error('server-correction')
      const p = bot.entity.position, v = bot.entity.velocity, goal = path[next]
      const beside = q => Math.hypot(q.x+.5-p.x,q.z+.5-p.z)
      // He may have come down beyond the block he was making for.
      const reached = halt || !bot.entity.onGround ? -1 : [3,2,1,0].map(n => next+n).find(n => n < path.length-1 && level(n) && beside(path[n]) < .35) ?? -1
      if (reached >= 0) { next = reached+1; still = 0; continue }
      if (p.y < Math.min(goal.y,path[next-1]?.y ?? goal.y)-1.2) throw Error('route-changed')
      if (!halt && waiting(goal.toArray())) halt = true // Stop on the block ahead, on stairs as well.
      if (++still > 120) throw Error('stalled')
      // As far ahead as the way is straight and level.
      let ahead = next
      const along = (a,b) => path[b].x-path[a].x+','+(path[b].z-path[a].z)
      while (!halt && next && ahead < path.length-1 && ahead < next+3 && path[ahead+1].y === goal.y && along(ahead,ahead+1) === along(next-1,next)) ahead++
      const last = halt || next === path.length-1, aim = path[ahead], dx = aim.x+.5-p.x, dz = aim.z+.5-p.z, left = Math.hypot(dx,dz)
      const floor = bot.blockAt(new Vec3(p.x,p.y-.5,p.z).floored(),false), climb = goal.y > p.y+.1
      const sprint = run && !halt && ahead >= next+2 && bot.entity.onGround && !icy(floor)
      const speed = climb ? .15 : Math.min(sprint ? .28 : .2,Math.max(last || icy(floor) ? 0 : .15,left*(icy(floor) ? .1 : .4)))
      const wantX = left ? dx/left*speed-v.x : 0, wantZ = left ? dz/left*speed-v.z : 0
      const landed = last && bot.entity.onGround && level(next) && beside(goal) < (run ? .3 : .14) && Math.hypot(v.x,v.z) < (run ? .08 : .012)
      calm = landed ? calm+1 : 0
      if (calm >= (run ? 1 : 3)) return {from:begin,completed:next,steps:next-begin,halted:halt && next < path.length-1,error:beside(goal)}
      const push = !landed && Math.hypot(wantX,wantZ) > (icy(floor) || !bot.entity.onGround ? .012 : .05)
      if (push) await bot.look(Math.atan2(-wantX,-wantZ),0,true)
      bot.setControlState('forward',push)
      bot.setControlState('sprint',push && sprint)
      bot.setControlState('jump',climb && bot.entity.onGround && beside(goal) < 1.15)
      await bot.waitForTicks(1)
    }
    throw Error('walk-timeout')
  } finally { bot.off('forcedMove',pushed); bot.clearControlStates() }
}
module.exports = {glide, icy, lane}
