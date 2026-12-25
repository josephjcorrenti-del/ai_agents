'use strict'
const test = require('node:test')
const assert = require('node:assert')
const {spawn} = require('node:child_process')

test('a line longer than the pipe arrives whole, also when it is read late',async () => {
  const code = `const {report,quiet} = require('./report.cjs'); quiet(); console.log('noise'); report({text:'\u00e9'.repeat(200000)}); report({last:true})`
  const child = spawn(process.execPath,['-e',code],{cwd:__dirname,stdio:['ignore','pipe','inherit']})
  await new Promise(done => setTimeout(done,300))
  let text = ''
  child.stdout.setEncoding('utf8').on('data',part => { text += part })
  assert.strictEqual(await new Promise(done => child.on('close',done)),0)
  const [first,last,rest] = text.split('\n')
  assert.strictEqual(JSON.parse(first).text.length,200000)
  assert.deepStrictEqual([JSON.parse(last),rest],[{v:1,last:true},''])
})
