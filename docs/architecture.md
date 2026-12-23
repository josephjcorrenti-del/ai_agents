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
order on experiment_002. The work stream reuses the existing action checks and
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
No knowledge or agent capability changes are part of this boundary.

### Shared knowledge extraction: initial implementation

`src/minecraft_knowledge/data/java-1.21.1.json` contains supported vanilla
recipes and gather rules; `production-policy.json` contains production and
scouting budgets and ranking priorities. Python resolves the supported scope
through `minecraft_knowledge.vanilla`; Mineflayer reads the same recipe and
log definitions. The adapter still checks live registry recipes, inventory,
health, reach and authorization independently. The planner remains deterministic:
JSON supplies facts and policy, not executable instructions. Only the existing
Java 1.21.1 scope is supported; mod, world and personal resolution and further
behavioral policy extraction remain outstanding.

### Decision selection boundary

The domain-independent `ai_agent_core.choice.rank` compares feasible candidates
using ordered metrics. Minecraft production and level exploration supply metrics;
production-policy.json supplies priorities, wood confidence/effort weights and
biome preferences. These preferences do not authorize movement or mutations.
Live geometry, inventory reconciliation, task state and adapter safety remain
executable. Policy loading checks scope, budgets, ranking keys and numeric ranges.
This is deterministic decision support, not an inference provider or a complete
world/personal knowledge resolver. Remaining hardcoded procedure choices and
adapter facts require separate inventory and validation.
