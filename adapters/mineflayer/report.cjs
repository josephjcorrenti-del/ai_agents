'use strict'
// Send one event per line to Python. A pipe takes only 64 KB at a time and then refuses, so the rest waits until there is room.
const fs = require('node:fs')
const patience = 20000 // Milliseconds without any progress before the reader counts as gone.
const nap = new Int32Array(new SharedArrayBuffer(4))

function report(event) {
  const line = Buffer.from(JSON.stringify({v:1,...event})+'\n')
  let sent = 0, since = Date.now()
  while (sent < line.length) {
    try {
      sent += fs.writeSync(1,line,sent)
      since = Date.now()
    } catch (error) {
      if (error.code !== 'EAGAIN' || Date.now()-since > patience) throw error
      Atomics.wait(nap,0,0,2)
    }
  }
}
// Keep whatever libraries print away from the events.
function quiet() { process.stdout.write = () => true }
module.exports = {report, quiet}
