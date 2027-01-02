'use strict'
const test = require('node:test')
const assert = require('node:assert/strict')
const {wear} = require('./wear.cjs')
test('he puts on armour where he wears none, and keeps what he has on', async () => {
  const slots = [], bag = [{name:'iron_helmet',maxDurability:165},{name:'leather_boots',maxDurability:65},{name:'iron_boots',maxDurability:195},{name:'iron_sword'}]
  slots[5] = {name:'chainmail_helmet'}
  const put = {feet:8,head:5,torso:6,legs:7}
  const bot = {inventory:{slots,items:() => bag},equip:async (item,place) => { slots[put[place]] = item }}
  assert.deepEqual(await wear(bot,new AbortController().signal),['chainmail_helmet','iron_boots'])
})
test('diamond takes the place of iron, but not of what is enchanted or as good', async () => {
  const bag = ['helmet','chestplate','leggings','boots'].map(kind => ({name:'diamond_'+kind,maxDurability:400}))
  const slots = [], put = {feet:8,head:5,torso:6,legs:7}
  slots[5] = {name:'iron_helmet',maxDurability:165,enchants:[]}
  slots[6] = {name:'iron_chestplate',maxDurability:240,enchants:[{name:'protection',lvl:1}]}
  slots[7] = {name:'netherite_leggings',maxDurability:555,enchants:[]}
  const bot = {inventory:{slots,items:() => bag},equip:async (item,place) => { slots[put[place]] = item }}
  assert.deepEqual(await wear(bot,new AbortController().signal),['diamond_helmet','iron_chestplate','netherite_leggings','diamond_boots'])
})
