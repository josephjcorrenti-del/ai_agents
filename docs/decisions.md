# AI agents · Phase 0 decisions

Original order retained. Gaps refer to todo-list.md or the consolidation index in discussed.md. Modules 086–089 initially live in ai_agent_core.

| ID | Decision |
|---|---|
| 002 | Separate Minecraft interactions from behavior. |
| 003 | Separate knowledge from executable behavior. |
| 006 | Develop vanilla support before mods. |
| 007 | Support version-specific knowledge and overrides. |
| 008 | Default to ordinary survival rules. |
| 009 | Allow concurrent agents to share AI resources. |
| 010 | Maintain tests, architecture documentation, decisions and TODOs. |
| 011 | Every Minecraft agent starts as a Generalist. |
| 013 | Retain memories and all acquired skills including Generalist abilities through specialization. |
| 014 | Allow multiple individuals per class. |
| 020 | Require demonstrated competence for specialization. Allow multiple qualifications and one primary profession. |
| 021 | Experience alone cannot qualify an agent. |
| 022 | Track individual competency and performance histories. Reassess qualifications after relevant mechanics or software changes. |
| 023 | Evaluate software readiness separately from individual readiness. |
| 025 | Authorized project managers may deploy and recall agents. |
| 026 | Enforce computing limits independently of project managers. |
| 027 | Preserve individual visual identity. |
| 028 | Allow appearance to reflect changing occupations. |
| 029 | Support apprenticeships and knowledge transfer. |
| 030 | Match task tags against capabilities. |
| 031 | Support task dependencies and generated prerequisites. |
| 032 | Allow requests for assistance and resources. |
| 033 | Share persistent knowledge within a world. |
| 034 | Scope environmental facts to their world and dimension. |
| 035 | Track provenance, confidence and freshness. Preserve superseded observations. |
| 036 | Distinguish observations, deductions and confirmed facts. |
| 037 | Support material reservations and inventory reconciliation. |
| 040 | Support multi-agent tasks. |
| 041 | Agents may identify unmet organizational needs. |
| 042 | Agents may propose professions and qualifications. |
| 043 | Require evidence and expected benefits for proposals. |
| 044 | Allow trials, evaluation and retirement of professions. |
| 045 | Separate defining professions from developing software capabilities. |
| 047 | Never apply one world’s local facts as facts about another. |
| 048 | Record where learned knowledge applies. |
| 049 | Make exploration versus reuse configurable. |
| 050 | Keep alternatives, evaluations, failures and failure conditions for reconsideration. |
| 051 | Support controlled comparisons of learning strategies. |
| 055 | Decouple inference services from agent execution. |
| 056 | Use configurable, versioned personality models. |
| 058 | Maintain a neutral personality control. |
| 061 | Keep agent_research an independent data engineering project. |
| 062 | Use data_engineering_core where applicable. |
| 063 | Preserve experimental provenance and reproducibility. Version datasets and experiment configurations independently of application releases. |
| 064 | Separate operational data from analytical processing. |
| 066 | Represent operating environments generically. |
| 067 | Support embodied and non-embodied agents. |
| 068 | Support finite, recurring, continuous and conditional objectives. |
| 069 | Support optimization and monitoring objectives. |
| 070 | Prioritize competing objectives and resources. |
| 071 | Delegate authority explicitly through configuration. Deny unspecified consequential actions. |
| 072 | Enforce policy outside AI reasoning. |
| 073 | Agents cannot extend their own authority. |
| 074 | Support revocation, suspension and immediate stops. |
| 075 | Audit consequential actions and their authorization. |
| 076 | Support observation-only and dry-run modes. |
| 077 | Scope administrative policy by environment. |
| 078 | Support cross-platform implementations. |
| 079 | Model identity, personality, interests, qualifications and profession independently. |
| 080 | The human owner retains ultimate authority. |
| 081 | Keep knowledge_core domain-independent. |
| 082 | Keep environment_core domain-independent. |
| 084 | Allow domain extensions without changing shared cores. |
| 085 | Knowledge and environment services work independently without inference. |
| 086 | Keep domain-independent task management in ai_agent_core/task_core.py. |
| 087 | Enforce policy independently of domain and reasoning in policy_core.py. |
| 088 | Use a provider-independent inference interface in inference_core.py. |
| 089 | Use common event formats for operations and audits in telemetry_core.py. |
| 090 | Version explicit shared contracts, including common knowledge and environment access interfaces and metadata. |
| 091 | Share ai_agent_core across domains. No shared core depends on a domain implementation. |
| 092 | Logical boundaries do not require separate repositories. |
| 093 | Implement incrementally according to approved TODOs. |
| 094 | Relationships belong to ai_agent_core. |
| 095 | Relationships are directional and may be asymmetric. |
| 096 | Relationships can deteriorate, recover and change through experience. |
| 097 | Personality influences perception without fixing compatibility. |
| 098 | Perceptions may be incomplete or inaccurate and can be revised. |
| 099 | No automatic access to another agent’s private opinions. |
| 100 | Relationships may influence communication, cooperation and voluntary choices. |
| 101 | Relationships cannot override permissions or obligations. |
| 102 | Persist relationships across environments for continuing identities. |
| 103 | Record supporting events and provenance for relationship changes. |
| 104 | Personality types define configurable attribute distributions. |
| 105 | Allow individual variation within a type. |
| 106 | Preserve identity, baseline personality and personal experience across worlds. |
| 107 | Generate populations independently of worlds. |
| 108 | Support persistent, fresh, mixed and experimental populations. |
| 109 | Allow current personality attributes to evolve through experience. |
| 110 | Retain baseline and change history for research. |
| 111 | Maintain a persistent workforce population independent of deployment. |
| 112 | Use configurable recruitment weights. Record probabilities, eligible candidates and outcome. |
| 113 | Allow configurable probability of recruiting a new individual. |
| 114 | New recruits generated from scratch begin as inexperienced Generalists. |
| 115 | Respect qualification requirements and delegated authority in recruitment. |
| 116 | Give persistent entities unique IDs independent of names. |
| 117 | Support configurable random seeds. |
| 118 | Save, restore and branch experimental state without altering originals. |
| 119 | Recover gracefully from interrupted tasks, outages and restarts. |
| 120 | Isolate experiments from operational environments. |

## Persistence and governance

| ID | Decision |
|---|---|
| 121 | Version persistent schemas and support migrations. |
| 122 | Separate configuration and credentials from application source. |
| 123 | Preserve historical IDs after consolidation or supersession. |

## Technology choices confirmed in discussion

| ID | Decision |
|---|---|
| 124 | Use Python for the shared cores and agent behavior. Prioritize readability and reuse. |
| 125 | Confine Java to Minecraft integration where needed. |
| 128 | Support interchangeable Minecraft adapters. |
| 129 | Vanilla requires an unmodified client and server. |

## First playable adapter

| ID | Decision |
|---|---|
| 141 | Use a Node.js Mineflayer adapter for the initial Java Edition 1.21.1 player. Python owns commands and evaluates results through an explicit versioned interface. |

## Presence and home bases

| ID | Decision |
|---|---|
| 142 | Refine 067. Identity persists independently of a body. Roles define capabilities and tasks determine whether physical presence is needed. Project managers, architects and researchers default to headless work. |
| 143 | Headless agents use authorized observations, communications and knowledge. They can request scouting for missing information. Temporary embodiment depends on authorization and availability. The AI core manages assignments and the Minecraft interface manages game connections. |
| 144 | Home base is a named site in a particular world and dimension. World spawn, personal respawn, home base and a task's return point have separate meanings even when coordinates coincide. Home may be unset. Changing one does not change the others. |
| 145 | Evaluate farm and base sites independently. Apply the world's version, settings and loading requirements when planning infrastructure. |
| 146 | Use generic create objectives with inventory targets and recipe-driven prerequisites. |
| 147 | Retain per-profile authentication tokens outside the repository in a user-only directory; serialize access and allow manual cache removal. |

### 155 · Chunk-aligned observations and shallow excavation
The existing session log remains authoritative. Current-chunk 16x16 observations
supplement the local 11x11 action survey at the current feet height; unknown
cells are not evidence of absence. Task-local terrain merges incrementally;
active planning is filtered by configured radius. Full historical cache eviction
and ring-specific resolution remain follow-up work. Extended stone-search legs
use fresh geometry and the existing live movement checks. After three search
legs, create may attempt a staircase with a configurable 1–5 block depth limit.
Only visible, allowlisted blocks may be cut; verify health, floor, neighboring
blocks, tool and return position. Stop on unconfirmed actions, never retry a
mutation automatically. Verify collected cobblestone and reconcile inventory
before continuing the existing production planner. Live validation is required.

### 156 · Open-air staircase planning
Open-air staircase planning may extend the cut column by at most three gravity
blocks, only with observed air above. Cut top down with existing visibility
and reach checks; reject taller or capped columns. Rank all cardinal directions
by feasible depth and cut cost. Relocation may use already observed terrain
when new coverage is unavailable, but only fresh level geometry authorizes travel.

### 157 · Excavation recovery
Excavation movement failures with a confirmed healthy final state preserve the
observed inventory delta separately from recovery status. Recovery is bounded
and uses freshly checked ascending steps to open terrain; it does not teleport
or remove supporting blocks. Visible adjacent head-height stone may be mined
before ascent when the surrounding blocks and exit remain safe. No speculative
escape digging is authorized yet.

### 158 · Local production before recovery
Stone acquisition may use a verified stationary adjacent foot/head-height cut, never the player's supporting block. Recheck reach, visibility, neighboring materials and inventory before harvesting. Prefer local production over ascent when safe; a table may occupy a known dead-end alcove only if another walkable exit remains. Escape construction remains a separate capability.


## Shared JSON knowledge

| ID | Decision |
|---|---|
| 148 | Maintain authoritative, language-independent JSON knowledge shared by agents, server-side tools, client-side tools and GUIs, independently of any adapter or inference service. |
| 149 | Keep executable knowledge modules version-independent; rename vanilla_1_21_1.py to vanilla.py during the refactor. Store version-specific facts, rules and applicable procedures in JSON. |
| 150 | Maintain one authoritative definition per knowledge item and scope; do not duplicate declarative knowledge across implementations. |
| 151 | Separate declarative decision policies and procedures from executable algorithms and capabilities. |
| 152 | Resolve knowledge by applicable domain, vanilla rules, edition, version, mods, modpack, world and individual scope. World observations and personal experience supplement rather than override game mechanics. |
| 153 | Validate knowledge using shared, versioned schemas and consistent resolution contracts. |
| 154 | Preserve independent authorization and live safety verification regardless of knowledge-driven decisions. Decision 129 continues to govern vanilla experiments. |

## 159 · Deployment configuration implementation

Separate server, experiment, player and authorization JSON records. Require
explicit runtime experiment and player identifiers. Keep local records private;
examples grant no authority. Bind trial and startup grants to the resolved
identity and preserve independent live safety checks.

## Knowledge resolution

IDs 155–159 were assigned later to decisions that were already recorded here. Their wording is unchanged.

| ID | Decision |
|---|---|
| 160 | Refine 152. Resolve version mechanics, then default policy, then world policy, then agent policy. Objects merge by key; lists and values replace. World and agent files change policy only, never mechanics. |
| 161 | Refine 153. Knowledge lives in the top-level `knowledge/` directory. Every language's loader must pass `knowledge/conformance` and refuse invalid data before any connection. |
| 162 | Refine 154. Capability ceilings, required hazards and live safety checks stay in executable code. Knowledge can narrow them but cannot widen them. |
| 163 | Refine 031 and 146. A tool needed to gather a material is a prerequisite. The planner derives it from knowledge and orders never name it. |
| 164 | Refine 154. An agent obeys chat from one player, named by `commands_from` in its bound authorization grant and recognized by the sender ID the server attaches. Phrases and replies live in JSON; chat text is only compared with them. |
| 165 | An agent may protect itself without an order: eat carried food, move away from danger, fight when cornered, shelter at night and sign out when nearly dead. The adapter confirms the danger, the hour or the enclosure itself before allowing such a move. |
| 166 | Run from hostile mobs first and fight only when cornered or followed. Never fight a mob that explodes. Signing out is the last resort. |
| 167 | Take only food from containers, only on the owner's order or before one while hungry. Every known food is listed as eaten or avoided. Raw pork is avoided. |
| 168 | Refine 144. The owner sets home by calling the agent to the place, so the arrival point is one it has stood on. Earlier homes stay known as sites. Sites are private state, recorded per world, outside Git. |
| 169 | A gathering order means extra units, not a stock level. It keeps its progress through danger and nights. Only what was gathered for the order goes into a chest at home. |
