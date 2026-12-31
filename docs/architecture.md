# Architecture

What the code does today. What is planned is in [todo-list.md](todo-list.md), and why things are as they are is in [decisions.md](decisions.md).

## Packages

| Package | Responsibility |
|---|---|
| `src/ai_agent_core` | Knows no game. `task_core` runs bounded tasks, `methods` chooses a method for a situation, `choice` ranks candidates, `assignments` keeps open orders, `diary` paces own work, `goals` keeps what an agent wants for itself, `inference_core` asks a model to choose from a list, `state` lets several agents share files, `experience` remembers what worked, `records` and `schema` read and check JSON, `state` says where private files live. |
| `src/minecraft_knowledge` | Loads, checks and merges `knowledge/`, expands recipes, and knows how items are named, also those of a mod. |
| `src/minecraft_agent_core` | What agents decide: planning, routes and maps, searching, farming, danger, shelter, bases and outposts, understanding orders, own work, and what a model is told. |
| `src/minecraft_interface` | Configuration, the player session, private state, and the live session that connects orders, plans and the adapter. |
| `adapters/mineflayer` | The Node process that plays: packets, physics, sight, and a check of every action against the live world. |
| `knowledge` | Shared JSON, see below. |

Each package imports only from those above it in this order: `ai_agent_core`, `minecraft_knowledge`, `minecraft_agent_core`,
`minecraft_interface`. `tests/test_boundaries.py` checks it. The commands `travel`, `supplies` and `recall` read the
configuration only when they are started.

Named in the decisions but not built: `knowledge_core`, `environment_core`, `policy_core`, `inference_core`,
`telemetry_core` and the separate `agent_research` project. No language model is used. Every choice is made by
rules in code and data in JSON. Packages are added only when a task needs them.

## How an order runs

1. `join` starts a live session (`minecraft_interface/live.py`) and one Node process that stays signed in.
2. The adapter hears one player, recognized by the sender ID the server attaches. `requests.py` and `places.py` compare the words
   with the phrases in `policy.json`. Text is never executed.
3. The planner (`caesar.py`) works a “make” order back to what is missing, from what is carried, what the chests held when last opened,
   and what has been seen. It plans again after every step. Other orders have their own flow in `live.py`.
4. Each step is one request to the adapter, such as `navigate`, `withdraw`, `craft` or `fell`. The adapter checks the live world itself
   and refuses what is unsafe. Python then checks the result again (`verify` in `player.py`).
5. Danger, dusk, a storm or a new order interrupts. The order is kept and taken up again.

The adapter allows 300 actions after each message from the owner, and lets the planner take up old orders by itself five times.
Work an agent chose itself may go on until it is told to stop, with 300 actions for each piece of it.

## The team

| Agent | Role | Body |
|---|---|---|
| Adam | Carries out the work | Yes, one signed-in account |
| Caesar | Plans, keeps open orders and proposes useful work (`caesar.py`, `initiative.py`, and `assignments.py` of the core) | No |
| Hermione | Keeps the records: chests, recipes and places (`hermione.py`, `cookbook.py`, `places.py`), and of the mine: ways, tunnels, ore left behind, dangers, and the room with what its chest holds (`mine.py`) | No |
| Magellan, Columbus, Cortes, Buzz | Choose where to search and chart: north, east, south, west (`explorers.py`, `chart.py`). Each also announces the tunnels in its direction | No |

Planned, not built: a house elf for Hermione, fairies for the explorers and people for the personality tests, on a modded copy of the world
(decisions 313-315).

The agents without a body run in Adam's session and speak through Adam. All of them use the same checks, limits and authorization.

## Python and Node

Requests and events are JSON lines with a version number. Three ways of connecting are in use:

| Way | Used by | Connection |
|---|---|---|
| Live | `join` | One, until the owner ends it |
| Work | `create PRODUCT N` | One for the whole order, up to 300 requests |
| Single | The other typed commands | One for each action, so that a new sign-in confirms the result |

Positions are what the client observes, not independent measurements by the server. The world name is a label from the
configuration and cannot prove which save the server runs.

## Private state

Under `~/.local/state/ai_agents`, for this user only and never in Git:

| File or folder | Content |
|---|---|
| `auth` | Sign-in caches |
| `sessions.jsonl`, `tasks.jsonl` | Every action and task. The record that chest contents and stations are read from |
| `talk.jsonl` | What was said to the agents and what they answered |
| `atlas` | The map of each world, by chunk |
| `mines` | What is known of the mine in each world. The map in `atlas` covers only the surface |
| `sites.json` | Home, named places, laid-out fields, chests kept for one thing and the owner's signs at chests, per world |
| `goals` | What each agent has set itself, and which goals it leaves alone for now |
| `assignments`, `explorers`, `initiative` | Open orders, search progress and when each piece of own work rests |
| `experience`, `recipes` | Lessons of each agent, and the recipes a server announced |

## Tests

| Check | What it covers |
|---|---|
| `tests/`, `npm test` | Rules and decisions in Python and Node |
| `scripts/check_bridge.py` | The contract between Python and Node |
| `scripts/check_full_stack.py`, `scripts/check_live.py` | Whole orders through the real session and adapter in a simulated world |

All of them run in CI. The simulation is kinder than the game in places, so what depends on the server's timing is also tried on
a private vanilla server (decision 237). That test is not part of the repository.

## Deployment configuration

Runtime experiment and player IDs resolve private JSON records through
`minecraft_interface.configuration`. Servers own endpoints, versions and local
launcher directories; experiments own world and tuning; players own identity
and UI; authorization binds grants to the resolved endpoint, version, world
and identity. The adapter receives only the existing resolved gameplay payload.
Server management owns service installation, preflight and graceful shutdown. `minecraft_interface/host.py` keeps an agent in the world as a service. `minecraft_knowledge/watch.py` notices changed knowledge files for sessions that are running.
A player record may name an `agent`, which selects its policy override.

## Shared knowledge

`knowledge/` is plain JSON with no dependency on Python, Node or an inference service.

| Path | Content |
|---|---|
| index.json | Supported scopes, the default scope and their files |
| minecraft/java-1.21.1.json | Mechanics: protocol, recipes, fuels, wood, gather rules, tools, weapons, foods, mobs, crops, trees and block groups |
| minecraft/policy.json | Defaults: methods, budgets, priorities, distances, the team, own work, chat phrases and replies |
| worlds/ID.json, agents/ID.json | Optional policy overrides, matched to the world label and the player's `agent` field. No world has one yet |
| schemas/ | JSON Schema for each file |
| conformance/ | Cases every loader must pass |

Loaders: `minecraft_knowledge.resolver` and `adapters/mineflayer/knowledge.cjs`. Both check
schemas, references and contradictions, such as a hazard listed as safe to cut. They support
only the schema keywords in use and refuse others. Python resolves knowledge with the
deployment record, before sign-in. The adapter validates again before it connects.

### How a decision is made

`ai_agent_core.methods.Strategy` knows nothing about Minecraft. Policy maps a situation to an
ordered list of methods. Each method names a registered skill, the facts it requires and an
optional budget. The first applicable method runs. An exhausted one stops the task.
`ai_agent_core.choice.rank` orders feasible candidates by configured metrics.

For example, `cut.no_target` lists `recover`, `excavate`, `reclaim_station`,
`pack_station`, `search`: climb out if confined, dig here if this spot is unworked, pick up the table
placed for this order, otherwise make one to carry, then look elsewhere. JSON contains no
expressions or code. `CraftOrder` supplies the facts and the skills.

### What lives where

| In JSON | In code, and why |
|---|---|
| Recipes, yields, stations, tool classes, protocol | Recipe expansion, cycle detection and exact inventory reconciliation: algorithms |
| Block groups: hazards, stable, cuttable, soils, neighbors | Shape, footing, reach, sight and clearance checks: live safety |
| Which method follows which outcome, and budgets | Skills that carry a method out, and capability ceilings |
| Exploration, wood and landscape weights | A* and frontier search, 11×11 survey and chunk geometry |
| Chat phrases, replies, arrival distance and travel budget | Who may give orders, sender ID check, interruption at each waypoint |
| Tool preference, mixed-wood and mixed-plank rules | Tool wear, enchantment and harvest checks: live safety |
| Order and gather limits, up to the ceilings | Authorization, health, hunger and daylight stops, the adapter's limit of 300 actions |
| Crops, trees, foods, mobs and weapons | Where to stand, what is ripe, whether a tree grew by itself: checks on live blocks |
| Distances, stocks, pauses and priorities of an agent's own work | Carrying the work out and stopping for an order or danger |

Known exceptions in code: the adapter can place and use a crafting table, a furnace, a chest, a bed, a torch and a water bucket, so
their names appear where those skills are implemented. Kinds of tools and ore are told by the end of the name, such as `_pickaxe`, `_hoe`
and `_ore`. Safety limits and required hazards stay in code on purpose (decision 162). Version 1 harvest requests may omit the item, which
then means `red_sand`.

## Another game, or mods

Nothing of this is built. This is where it would go, and what still stands in the way.

**Minecraft with mods**

- A mechanics file of its own for each set of rules, listed in `index.json` with its own `rules` name. `resolve(rules=...)` already finds
  it. The server record has no field for it yet.
- Names such as `create:brass_ingot` pass every check, and he says “brass ingot”.
- New tools, fuels, foods, mobs, crops and recipes are data. New blocks need an entry in the block groups when they hurt or fall.
- In the way: the client library knows only the blocks and items of the game itself (on the to-do list), and an ore or tool whose name does not
  end in `_ore` or `_pickaxe` is not recognized.

**Another game, such as Factorio**

- Packages beside those of Minecraft: `factorio_knowledge`, `factorio_agent_core`, `factorio_interface`, an adapter under `adapters/`,
  and `knowledge/factorio/` with its own index and schemas. They import only `ai_agent_core`.
- Ready to use from `ai_agent_core`: tasks with budgets, methods and priorities from data, open orders, pacing of own work, experience,
  strict JSON with layered overrides and schemas, private state.
- In the way: `live.py` is one function of about 3,200 lines. Hearing orders, interrupting, resuming and finding own work are the same for any game,
  but sit in it together with everything about Minecraft. Take that loop out before the second game starts, not after.

### Changing behavior

- New recipe: add it to `recipes`. Its inputs must be gatherable or craftable, and the live game registry must agree.
- New agent: add `agents/ID.json` with only the differences, then set `"agent": "ID"` on the player record.
- World-specific strategy: add `worlds/ID.json`, for example with a different `need.mine` list.
