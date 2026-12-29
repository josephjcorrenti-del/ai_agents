'use strict'
// Ask the server what is in his bag. When no answer comes he goes on with what he knows: that is no reason to end the session.
const patience = 3000
async function settle(bot, ms=patience) {
  if (typeof bot._syncWindow !== 'function') return false
  let timer
  const asked = Promise.resolve().then(() => bot._syncWindow(bot.inventory)).then(() => true,() => false) // It may still fail long after he has gone on.
  try { return await Promise.race([asked,new Promise(done => { timer = setTimeout(() => done(false),ms) })]) } finally { clearTimeout(timer) }
}
module.exports = {settle}
