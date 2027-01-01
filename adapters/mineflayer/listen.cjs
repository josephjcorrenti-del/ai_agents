'use strict'
// Hear one authorized player and speak in chat. Meaning is decided by the planner, not here.
const reach = 64 // How far away a player is reported who may be walked to.
const farthest = 160 // Nobody further away is ever reported.
const allowance = 480 // World actions permitted after each heard message.
const renewals = 5 // How often the planner may go on with a remembered order before the owner speaks again.

function ears(bot, speaker) {
  if (typeof speaker !== 'string' || !/^\w{1,16}$/.test(speaker)) throw Error('invalid-command')
  const player = () => Object.values(bot.players ?? {}).find(p => p.username?.toLowerCase() === speaker.toLowerCase())
  const heard = []
  let moves = 0, left = renewals, closed = false, nudged = false, wake = null
  const notify = () => { wake?.() }
  // The server attaches the sender's ID. Names and message text can be imitated.
  bot._client.on('playerChat', ({sender, plainMessage}) => {
    const uuid = player()?.uuid
    if (!uuid || sender !== uuid || typeof plainMessage !== 'string' || heard.length >= 10) return
    heard.push(plainMessage.slice(0,256))
    notify()
  })
  return {
    waiting: () => closed || nudged || heard.length > 0,
    // The planner has an order of its own waiting.
    nudge() { nudged = true; notify() },
    close() { closed = true; notify() },
    // Loaded players only. This is what a nameplate shows, not a line of sight.
    // With `sight`, `place` tells where the player is up to that far away, to note the place and not to go there.
    locate(sight) {
      if (sight !== undefined && !(Number.isSafeInteger(sight) && sight >= 0 && sight <= farthest)) throw Error('invalid-command')
      const known = player(), at = known?.entity?.position
      const seen = far => at && [at.x,at.y,at.z].every(Number.isFinite) && at.distanceTo(bot.entity.position) <= far ? [at.x,at.y,at.z] : null
      return {online: !!known, position: seen(reach), ...(sight === undefined ? {} : {place: seen(sight)})}
    },
    async listen(seconds, signal, typed=false) {
      if (!Number.isFinite(seconds) || seconds < 0 || seconds > 30) throw Error('invalid-command')
      if (seconds && !closed && !nudged && !heard.length) await new Promise(done => {
        const timer = setTimeout(end,seconds*1000)
        function end() { clearTimeout(timer); wake = null; signal.removeEventListener('abort',end); done() }
        wake = end
        signal.addEventListener('abort',end,{once:true})
      })
      const messages = heard.splice(0)
      nudged = false
      // The planner's own terminal may give orders too.
      if (messages.length || typed) { moves = allowance; left = renewals }
      return messages
    },
    // Work he chose himself may go on until he is told to stop. Each piece of it has the usual limit.
    renew(own=false) {
      if (!own && left <= 0) return false
      if (!own) left--
      moves = allowance
      return true
    },
    spend() { if (--moves < 0) throw Error('invalid-command') }
  }
}

function say(bot, text) {
  // A leading slash would run a command.
  if (typeof text !== 'string' || !/^[A-Za-z0-9"'][ -~]{0,99}$/.test(text)) throw Error('invalid-command')
  bot.chat(text)
}
module.exports = {ears, say}
