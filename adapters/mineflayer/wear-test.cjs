'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {wear} = require('./wear.cjs')
test('he puts on armour where he wears none, and keeps what he has on', async () => {
  const slots = [], bag = [{name:'iron_helmet',maxDurability:165},{name:'leather_boots',maxDurability:65},{name:'iron_boots',maxDurability:195},{name:'iron_sword'}]
  slots[5] = {name:'golden_helmet'}
  const put = {feet:8,head:5,torso:6,legs:7}
  const bot = {inventory:{slots,items:() => bag},equip:async (item,place) => { slots[put[place]] = item }}
  assert.deepEqual(await wear(bot,new AbortController().signal),['golden_helmet','iron_boots'])
})
