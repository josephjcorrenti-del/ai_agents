# Boundaries

One repository keeps the first integration changes testable together. The Python status client and Mineflayer player adapter are the first integrations.

| Owner | Responsibility |
|---|---|
| ai_agent_core | Identity, goals and relationships. Separate task, policy, inference and telemetry modules per 086–089. |
| knowledge_core | Reusable procedures and their applicability |
| environment_core | Scoped observations and history |
| minecraft_knowledge and minecraft_world | Version rules and world-specific facts respectively |
| minecraft_agent_core and minecraft_agents | Shared skills, individual profiles and professions |
| minecraft_interface | Translate game events and execute permitted actions |
| agent_research | Separate downstream project consuming recorded events |

The Minecraft layer may import shared components. Shared modules must remain usable without Minecraft. Add packages only when a task needs them.

## First interaction

The adapter reports the speaker and message. Validate authority, resolve the target in the current world, request movement and verify arrival from observed positions. Stop on cancellation, disconnect or loss of the target. This first deterministic test needs no inference host.

## Player contract v1

Python starts a local Node process for one explicit inspect or walk command. It sends one JSON request on stdin then closes stdin. The v1 response stream carries login, ready and end events as JSON lines. Failures may terminate before ready. The Node module owns Minecraft packets, UI, inventory reads, physics and releasing controls. Python checks the target displacement again using the two observations. Positions are client observations, not independent server measurements.

The current adapter supports one authenticated player using the configured account. It is a development probe, with no agent scheduler or grant of authority to operate unattended. The world field labels the metrics and cannot verify a server's save directory.

## Task execution

Decision 086 puts Task and TaskRun in ai_agent_core.task_core. The caller supplies
capabilities, completed prerequisites, one action callback and a success check.
A missing prerequisite blocks work. Only an explicit Retryable consumes a retry,
and every attempted action counts against the total. Cancellation propagates to
the caller. Runs have unique IDs and in-memory event histories. They do not
survive process exit. Capability matching does not grant authority.
Minecraft-specific objectives and simulations live in minecraft_agent_core.

LiveTravel owns the travel objective and chooses the next action from its current
observations. The interactive player command supplies the authenticated action
callback and records a task ID across the task and connection logs. Only a stopped
terrain obstruction can request a retry. The session remains operator initiated.

## Inventory planning

The interface records inventory totals scoped by the existing observation context.
minecraft_knowledge supplies selected vanilla 1.21.1 recipe yields.
minecraft_agent_core generates named Task prerequisites from inventory without
executing them. These task names are local to one preview. Planning a capability
does not grant it to the agent.

## Adam work trial

The generic `create <product> <quantity>` command authorizes a bounded production
order on the selected, authorized experiment. The work stream reuses the existing action checks and
one authenticated connection, with a 300-request ceiling and a health/hunger
stop. A fresh observation precedes each action. Stone search uses short level
routes into unsurveyed terrain, never speculative digging. Reissuing the order
replans from inventory; it is not durable task resumption. Storage, home return
and automatic survival recovery remain pending live validation and implementation.

## Deployment configuration

Runtime experiment and player IDs resolve private JSON records through
`minecraft_interface.configuration`. Servers own endpoints, versions and local
launcher directories; experiments own world and tuning; players own identity
and UI; authorization binds grants to the resolved endpoint, version, world
and identity. The adapter receives only the existing resolved gameplay payload.
Server management owns service installation, preflight and graceful shutdown.
A player record may name an `agent`, which selects its policy override.

## Shared knowledge

`knowledge/` is plain JSON with no dependency on Python, Node or an inference service.

| Path | Content |
|---|---|
| index.json | Supported scopes, the default scope and their files |
| minecraft/java-1.21.1.json | Mechanics: protocol, recipes, wood, gather rules, tools and block groups |
| minecraft/policy.json | Default methods, fallbacks, budgets, priorities and weights |
| worlds/ID.json, agents/ID.json | Optional policy overrides, matched to the world label and the player's `agent` field |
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
| Order and gather limits, up to the ceilings | Authorization, health, hunger and daylight stops, 300-request adapter limit |

Known exceptions in code: `crafting_table` is the only station the adapter can operate, so its
name appears where that skill is implemented and in the read-only table check. Version 1
harvest requests may omit the item, which then means `red_sand`.

### Changing behavior

- New recipe: add it to `recipes`. Its inputs must be gatherable or craftable, and the live game registry must agree.
- New agent: add `agents/ID.json` with only the differences, then set `"agent": "ID"` on the player record.
- World-specific strategy: add `worlds/ID.json`, for example with a different `need.mine` list.
