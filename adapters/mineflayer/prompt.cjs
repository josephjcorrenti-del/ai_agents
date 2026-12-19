'use strict'
const fs = require('node:fs')
const {spawn} = require('node:child_process')

function promptText(data) {
  const code = data.user_code ?? data.userCode
  if (typeof code !== 'string' || !/^[A-Za-z0-9-]{5,24}$/.test(code)) throw Error('invalid-code')
  return 'Open https://www.microsoft.com/link in Brave.\nPrivate sign-in code: ' + code +
    '\nReview the request. Keep the code private. Ctrl+C cancels.\n'
}

function prompt(mode, fail) {
  let display
  let tty
  function close() {
    if (display) display.kill()
    display = undefined
    if (tty !== undefined) {
      fs.writeSync(tty, '\x1b[2J\x1b[H\x1b[?1049l')
      fs.closeSync(tty)
      tty = undefined
    }
  }
  function show(data) {
    close()
    const text = promptText(data)
    if (mode === 'gui' || (mode === 'auto' && (process.env.DISPLAY || process.env.WAYLAND_DISPLAY))) {
      const child = spawn('/usr/bin/zenity', ['--text-info', '--title=Minecraft sign-in',
        '--width=540', '--height=240'], {stdio: ['pipe', 'ignore', 'ignore']})
      display = child
      child.once('error', () => fail('gui-unavailable'))
      child.once('exit', code => {
        if (child === display && code !== 0) fail('gui-closed')
      })
      child.stdin.on('error', () => {})
      child.stdin.end(text)
    } else {
      try {
        if (!process.env.TERM || process.env.TERM === 'dumb') throw Error()
        tty = fs.openSync('/dev/tty', 'w')
        fs.writeSync(tty, '\x1b[?1049h\x1b[2J\x1b[H' + text)
      } catch { fail('no-terminal') }
    }
  }
  process.once('exit', close)
  return {show, close}
}
module.exports = {prompt, promptText}
