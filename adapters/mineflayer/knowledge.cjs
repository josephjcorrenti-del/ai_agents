'use strict'
// Load the shared knowledge for this process. Invalid data stops before any connection.
const fs = require('node:fs')
const path = require('node:path')
const ROOT = path.resolve(__dirname, '../../knowledge')
const NOTES = new Set(['$schema','$defs','title','description'])
const FLUIDS = ['water','lava']
const REQUIRED_HAZARDS = ['lava','fire','soul_fire','magma_block','powder_snow']
const SAFE_GROUPS = ['open','gravity','excavation_stable','exposed_neighbor','side_cut_neighbor',
  'loose_neighbor','stump_soil','station_floor','station_wall','water_plant','field_soil','patch_soil']

const plain = v => v !== null && typeof v === 'object' && !Array.isArray(v)
const types = {
  object: plain, array: Array.isArray, string: v => typeof v === 'string',
  integer: Number.isSafeInteger, number: Number.isFinite, boolean: v => typeof v === 'boolean'
}
const own = (o,k) => Object.hasOwn(o,k)

// JSON.parse silently keeps the last duplicate key, so scan the text for repeats.
function parse(text) {
  const value = JSON.parse(text)
  const stack = []
  for (const [token,, colon] of text.matchAll(/("(?:[^"\\]|\\.)*")(\s*:)?|[{}[\]]/g)) {
    if (token === '{' || token === '[') stack.push(new Set())
    else if (token === '}' || token === ']') stack.pop()
    else if (colon) {
      const key = JSON.parse(token.slice(0,token.lastIndexOf('"')+1))
      if (stack.at(-1).has(key)) throw Error(`Duplicate knowledge key: ${key}`)
      stack.at(-1).add(key)
    }
  }
  return value
}
const load = (root,name) => parse(fs.readFileSync(path.join(root,name),'utf8'))

// The same JSON Schema subset as ai_agent_core/schema.py. Unsupported keywords are errors.
function check(value, schema, root=schema, at='$') {
  const need = (ok,reason) => { if (!ok) throw Error(`Invalid knowledge at ${at}: ${reason}`) }
  const rules = {
    $ref: r => check(value,root.$defs[r.replace('#/$defs/','')],root,at),
    type: r => need(types[r](value),`expected ${r}`),
    const: r => need(value === r,`expected ${r}`),
    enum: r => need(r.includes(value),`unsupported value ${value}`),
    required: r => { for (const k of r) need(own(value,k),`missing ${k}`) },
    properties: r => { for (const [k,s] of Object.entries(r)) if (own(value,k)) check(value[k],s,root,`${at}.${k}`) },
    additionalProperties: r => {
      for (const k of Object.keys(value)) if (!own(schema.properties ?? {},k)) {
        need(r !== false,`unknown key ${k}`)
        check(value[k],r,root,`${at}.${k}`)
      }
    },
    propertyNames: r => { for (const k of Object.keys(value)) check(k,r,root,`${at}.${k}`) },
    items: r => value.forEach((v,i) => check(v,r,root,`${at}[${i}]`)),
    minItems: r => need(value.length >= r,'too few items'),
    uniqueItems: r => need(!r || new Set(value.map(v => JSON.stringify(v))).size === value.length,'duplicate items'),
    minimum: r => need(value >= r,`below ${r}`),
    exclusiveMinimum: r => need(value > r,`must exceed ${r}`),
    maximum: r => need(value <= r,`above ${r}`),
    pattern: r => need(!value.includes('\n') && new RegExp(r).test(value),'malformed text')
  }
  if (own(schema,'type')) rules.type(schema.type)
  for (const [key,rule] of Object.entries(schema)) {
    if (NOTES.has(key) || key === 'type') continue
    if (!own(rules,key)) throw Error(`Unsupported schema keyword ${key}`)
    rules[key](rule)
  }
}

function need(ok,reason) { if (!ok) throw Error(`Invalid knowledge: ${reason}`) }
const within = (part,whole) => part.every(v => whole.includes(v))

const families = (mechanics,source) => Object.entries(mechanics.families)
  .filter(([,members]) => within(members,Object.keys(mechanics[source]))).map(([name]) => '$'+name)

function checkMechanics({fuels,trees,wood,recipes,gather,tools,blocks,families,crops,found}) {
  const products = Object.keys(recipes)
  const planks = Object.values(wood).map(r => r.product)
  need(!found.some(f => products.includes(f) || own(gather,f)),'a found item can be made or gathered')
  const known = [...products,...found,...Object.keys(gather),...planks,...Object.keys(wood)]
  need(own(fuels,'$planks') && Object.keys(fuels).every(f => f === '$planks' || known.includes(f)),'a fuel is unknown')
  need(planks.length,'no wood')
  need(!planks.some(p => products.includes(p)),'a plank recipe is defined twice')
  for (const [name,rule] of Object.entries(recipes)) {
    need(rule.inputs.every(({item}) => ['$planks','$log'].includes(item) || known.includes(item)),`${name} needs an unknown item`)
    need(within([...Object.keys(rule.or ?? {}),...Object.values(rule.or ?? {})],known),`${name} takes an unknown item instead`)
    need(!rule.station || products.includes(rule.station),`${name} has an unknown station`)
  }
  for (const [item,rule] of Object.entries(gather)) {
    const mine = rule.rule === 'mine'
    need(mine === own(rule,'source') && mine === own(rule,'tool'),`${item} gather rule is incomplete`)
    need(!mine || own(tools,rule.tool),`${item} needs an unknown tool class`)
    need((rule.rule === 'hunt') === own(rule,'animal'),`${item} hunting rule is incomplete`)
    need((rule.rule === 'forage') === own(rule,'plants'),`${item} foraging rule is incomplete`)
    need(!(rule.plants ?? []).some(b => blocks.hazard.includes(b) || FLUIDS.includes(b)),`${item} comes from a hazard`)
    need(rule.rule !== 'farm' || own(crops,item),`${item} is not a known crop`)
    need(rule.rule !== 'adjacent_trunk' || own(wood,item),`${item} is not a known wood`)
    need(!blocks.hazard.includes(rule.source ?? item),`${item} comes from a hazard`)
  }
  for (const [name,members] of Object.entries(families)) {
    need(within(members,products) || within(members,Object.keys(gather)),`family ${name} mixes or names unknown items`)
  }
  need(within(Object.values(trees.saplings),Object.keys(wood)),'a sapling grows into an unknown tree')
  for (const [name,crop] of Object.entries(crops)) {
    const sown = own(crop,'seed')
    need(sown === (own(crop,'ripe') !== own(crop,'stem')) && own(crop,'stem') === own(crop,'attached') && sown === own(crop,'soil') && sown !== own(crop,'keep'),`crop ${name} is incomplete`)
    need(gather[name]?.rule === 'farm',`crop ${name} is not gathered by farming`)
    need(![crop.block,crop.soil].some(b => blocks.hazard.includes(b) || FLUIDS.includes(b)),`crop ${name} grows on or as a hazard`)
  }
  for (const names of Object.values(tools)) need(within(names,products),'a tool has no recipe')
  need(within(REQUIRED_HAZARDS,blocks.hazard),'a required hazard is missing')
  need(blocks.water_plant.every(b => blocks.impassable.includes(b)),'water_plant contains something one can walk on')
  for (const group of SAFE_GROUPS) {
    need(!blocks[group].some(b => blocks.hazard.includes(b) || FLUIDS.includes(b)),`${group} contains a hazard or fluid`)
  }
}

// Numeric ceilings come from the schema here. Python also enforces them in code before planning.
function checkPolicy(policy,mechanics) {
  const {methods} = policy
  for (const [name,m] of Object.entries(methods)) {
    need(own(methods,m.needs_budget_of ?? name),`${name} depends on an unknown method`)
    need(['search_exposed','find_wood'].includes(m.use) === own(m,'legs'),`${name} has the wrong travel settings`)
    need((m.minimum_legs ?? 0) <= Math.min(m.legs ?? 12,m.excavation_legs ?? 12),`${name} minimum exceeds its travel limit`)
  }
  for (const [situation,names] of Object.entries(policy.responses)) {
    need(names.every(n => own(methods,n)),`${situation} names an unknown method`)
    const allowed = ['need.adjacent_trunk','wood.unsuitable'].includes(situation)
      ? ['find_wood','recover'] : ['cut_exposed','search_exposed','excavate','recover','pack_station','find_site','fetch_drop','reclaim_station']
    need(names.every(n => allowed.includes(methods[n].use)),`${situation} uses an unsuitable method`)
  }
  for (const key of ['mixed_wood_products','refuse_mixed_planks']) {
    need(within(policy[key],Object.keys(mechanics.recipes)),`${key} names an unknown recipe`)
  }
  for (const [kind,names] of Object.entries(policy.tool_preference)) {
    const tools = own(mechanics.tools,kind) ? mechanics.tools[kind] : []
    need(within(names,tools) && within(tools,names),`${kind} preference must rank every known tool`)
  }
  need(within(Object.values(policy.requests.items.materials),['$log',...Object.keys(mechanics.gather),...families(mechanics,'gather')]),'a material name means something that cannot be gathered')
  need(within(Object.keys(policy.initiative.products),Object.keys(mechanics.recipes)),'a product to have on hand has no recipe')
  need(within(policy.initiative.tools,Object.keys(mechanics.recipes)),'a tool to have on hand has no recipe')
  need(within(Object.keys(policy.initiative.stocks),['$log',...Object.keys(mechanics.gather),...families(mechanics,'gather')]),'a stock to keep cannot be gathered')
  need(within(Object.values(policy.requests.items.crops),Object.keys(mechanics.crops)),'a crop name means something that is not grown')
  need([...Object.keys(mechanics.recipes),...families(mechanics,'recipes')].includes(policy.campaign.return_for),'materials are returned for an unknown recipe')
  need(within(policy.requests.located,Object.keys(policy.requests.replies)),'a located reply is unknown')
  need(policy.grove.near < policy.grove.range,'the tree farm has no room')
  need(Object.keys(policy.mine.wants).sort().join() === Object.keys(policy.mine.depths).sort().join() &&
    within(Object.keys(policy.mine.wants),[...Object.keys(mechanics.gather),...mechanics.found]),'something to mine for is unknown')
  need(within([policy.mine.pickaxe,policy.mine.shovel,policy.farm.hoe],Object.keys(mechanics.recipes)),'a tool for the mine or the farm has no recipe')
  need(mechanics.tools.hard_pickaxe.includes(policy.mine.pickaxe),'the pickaxe for the mine cannot break iron ore')
  need(policy.mine.care.spare_above < policy.mine.care.mend_above && policy.mine.care.mend_above > policy.mine.care.mend_at,'tools would be put aside too early')
  need(own(mechanics.recipes,policy.mine.better) && policy.mine.better.endsWith('_pickaxe'),'the better pickaxe for the mine has no recipe')
  need(policy.mine.health > policy.danger.leave_below,'a trip to the mine would go too far')
  need(policy.chart.daylight >= 25*policy.chart.out,'a voyage would not be over by nightfall')
  const {keep,fight} = policy.danger, {mobs} = mechanics
  need(Object.keys(keep).sort().join() === Object.keys(mobs).sort().join(),'every known mob needs a distance to keep')
  need(fight.every(n => own(mobs,n) && !mobs[n].explodes),'a mob to fight is unknown or explodes')
  const {engage,leave_below} = policy.danger, {local,step} = policy.expedition, explorers = Object.values(policy.council.explorers)
  need(within(engage.foes,fight),'a mob to take on is not one to fight')
  need(engage.health > leave_below,'a fight would start too badly hurt')
  need(local.every((size,i) => size < (local[i+1] ?? step)),'local rings do not widen towards the first long one')
  need(new Set(explorers).size === explorers.length,'one explorer has two directions')
  const {eat,avoid} = policy.food
  need([...eat,...avoid].sort().join() === Object.keys(mechanics.foods).sort().join(),'every known food is either eaten or avoided')
  const phrases = Object.values(policy.requests.phrases).flat()
  need(new Set(phrases).size === phrases.length,'a phrase means two things')
  need(within(Object.values(policy.requests.items.aliases),[...Object.keys(mechanics.recipes),...families(mechanics,'recipes')]),'an alias names an unknown recipe')
  need(policy.exploration.clue_min_y <= policy.exploration.clue_max_y,'clue height range is reversed')
}

// Objects merge by key. Lists and values replace, so an ordering is always complete.
function merge(base,changes) {
  const result = {...base}
  for (const [key,value] of Object.entries(changes)) {
    result[key] = plain(value) && plain(result[key]) ? merge(result[key],value) : value
  }
  return result
}

function compose(mechanics,policy,overrides,root=ROOT) {
  const schema = name => load(root,`schemas/${name}.schema.json`)
  check(mechanics,schema('mechanics'))
  checkMechanics(mechanics)
  check(policy,schema('policy'))
  checkPolicy(policy,mechanics)
  const order = []
  for (const override of overrides) {
    check(override,schema('override'))
    order.push(override.scope.layer)
    need(!['schema_version','kind','scope'].some(k => own(override.policy,k)),'an override cannot change identity')
    policy = merge(policy,override.policy)
  }
  need(order.join() === ['world','agent'].filter(l => order.includes(l)).join(),'overrides are out of order')
  check(policy,schema('policy'))
  checkPolicy(policy,mechanics)
  return {mechanics,policy}
}

function override(root,layer,name) {
  if (!/^[A-Za-z0-9_]+$/.test(name)) throw Error('Invalid knowledge identifier')
  const value = load(root,`${layer}s/${name}.json`)
  need(value.scope?.id === name && value.scope.layer === layer,'override scope mismatch')
  return value
}

function resolve({version,world,agent,root=ROOT}={}) {
  const index = load(root,'index.json')
  check(index,load(root,'schemas/index.schema.json'))
  const scope = {...index.default,...(version === undefined ? {} : {version})}
  const equal = other => plain(other) && Object.keys(other).length === Object.keys(scope).length &&
    Object.keys(scope).every(k => other[k] === scope[k])
  const entry = index.mechanics.find(e => equal(e.scope))
  if (!entry) throw Error('Unsupported knowledge scope')
  const mechanics = load(root,entry.file)
  need(equal(mechanics.scope),'mechanics scope mismatch')
  const layers = []
  if (world !== undefined && fs.existsSync(path.join(root,'worlds',`${world}.json`))) layers.push(override(root,'world',world))
  if (agent !== undefined) layers.push(override(root,'agent',agent))
  return compose(mechanics,load(root,index.policy),layers,root)
}

// One adapter process serves one game version.
let active
function use(options) {
  const {mechanics,policy} = resolve(options)
  const blocks = Object.fromEntries(Object.entries(mechanics.blocks).map(([k,v]) => [k,new Set(v)]))
  active = {...mechanics,blocks,policy}
  return active
}
const current = () => active ?? use()
const is = (group,block) => current().blocks[group].has(block?.name)
const gatherRule = item => own(current().gather,item) ? current().gather[item] : undefined
const gatheredBy = rule => Object.keys(current().gather).filter(item => current().gather[item].rule === rule)
module.exports = {resolve, compose, parse, check, use, current, is, gatherRule, gatheredBy, ROOT}
