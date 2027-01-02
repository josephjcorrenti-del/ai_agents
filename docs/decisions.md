# AI agents · Decisions

Original order retained. Gaps refer to todo-list.md or to the list of earlier IDs at the end. Modules 086–089 initially live in ai_agent_core.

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
escape digging is authorized yet. Since then 262, 273, 312 and 336 allow
a few bounded ways out.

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
| 167 | Take only food from containers, only on the owner's order or before one while hungry. Every known food is listed as eaten or avoided. Raw pork is avoided. This is about getting food. Materials for an order also come from the chests at home, see 171 and 212. |
| 168 | Refine 144. The owner sets home by calling the agent to the place, so the arrival point is one it has stood on. Earlier homes stay known as sites. Sites are private state, recorded per world, outside Git. |
| 169 | A gathering order means extra units, not a stock level. It keeps its progress through danger and nights. Only what was gathered for the order goes into a chest at home. |
| 170 | Caesar is the planner and Hermione the keeper of records. Following 142 and 143, neither has a body. Each has its own agent knowledge file and speaks through the agent who carries out the work. |
| 171 | A campaign is planned again after every assignment, from what is carried, what the chests at home held when last opened, and what has been sighted. |
| 172 | Searches cover both sides of every direction before going further out. Progress is kept until sign-out. The adapter's limit on actions per order is not raised for them. |
| 173 | Hunt only for an order that needs it. Spare young, named and fenced animals. |
| 174 | Explorers will be Magellan, Columbus, Cortés and Buzz Aldrin. Following 129, a server mod that gives them bodies belongs on a separate modded test server, not in a vanilla experiment. |
| 175 | Before a count at home, the agent puts the carried ingredients of the goal into a chest there. Logs go back only when it carries too few planks of one kind for the recipe. |
| 176 | An agent plans routes on an atlas of what it has seen, by chunk: exact columns in its own chunk and one ring around it, a coarse grid two rings out. It surveys again after every leg. The atlas is private state per world, and the adapter still checks every step live. |
| 177 | Experience is kept per agent and adds to the rules of the game. It can make an agent more careful, or bolder within the limits in policy JSON and the ceilings in code. It never overrides a safety check. |
| 178 | Swimming in a straight line over still water, a drop of two blocks and cutting natural leaves are allowed on a journey. Leaves placed by a player are never cut. |
| 179 | Caesar keeps every order until it is done, set aside or dropped, across restarts. An idle agent gets its order back. The adapter allows five such resumptions per heard message, each with the usual limit on actions. |
| 180 | Every “make” order runs as a campaign. Products differ only in knowledge JSON. |
| 181 | An agent that stops because of trouble says where it is. |
| 182 | Smelting uses only an empty furnace. An agent never takes or adds anything in a furnace someone else is using. |
| 183 | Make a better weapon before a hunt only from what is carried and not needed for the goal. Never gather for it. |
| 184 | Refine 173 and 178. Natural leaves may be cut from under an animal that is hunted, so that it comes down. |
| 185 | Refine 172 and 174. Until they have bodies, the explorers work headless like Caesar and Hermione. Magellan looks north, Columbus east, Cortes south and Buzz west. Each keeps the progress of its own triangles, and Adam walks the one that is nearest and least known. |
| 186 | Refine 172. A search starts with small triangles around home and widens. Ground already on the map is skipped: for animals only when seen lately, for ores only when an agent stood in that chunk. Progress around home is kept across sign-outs. |
| 187 | Refine 166. An agent takes on a lone ordinary mob when it is healthy and carries a sword or axe. It waits for the mob instead of chasing it, and runs when hurt, outnumbered or facing a creeper, an archer or a stronger mob. |
| 188 | Refine 183. The better weapon is made at the start of any “make” order, under the same limits. |
| 189 | Refine 176. On charted ground an agent makes up to three moves of a planned route between surveys. It looks around at once after a refusal, where the chart ends, or when it follows a player. The adapter still checks every step live. |
| 190 | An agent crosses level ground in one slanting run instead of stopping at every corner. Walls and steps of one block beside the way do not slow it. Fluids, hazards and deeper drops still do. It walks and does not sprint, because sprinting costs food. |
| 191 | A live session never reads the whole session journal between actions. |
| 192 | Refine 182. An agent may use a cold furnace that holds nothing but fuel. It takes that fuel out, smelts with its own planks and puts the fuel back, also when it is interrupted. A furnace with anything in its input or output is left alone. The agent says why it could not use a furnace. |
| 193 | When the owner says that something is in the chest, the agent looks in the chests at home at once, also in the middle of an order. An open order that can now be finished goes first. |
| 194 | The explorers chart on the owner's order. They send the agent along the edge of the known land until no land within reach borders on unseen ground. The chart, the places nobody could reach and the way back are private state per world. |
| 195 | Refine 178. Once the land is charted, the agent may swim over open water: to land in sight first, otherwise straight out in each direction up to a limit in policy JSON. It starts only healthy, fed and with enough daylight, turns back when no land appears, and remembers each crossing so that it can go home. Every leg is checked on loaded water. No boats yet. |
| 196 | An agent out on the water goes to land before it stops, comes or shelters. |
| 197 | Refine 176. The map also records low ceilings, ice and drops too deep to see the bottom of. A step up or down needs a third free block over its lower side: an agent goes around, or cuts natural leaves there. A solid block one higher only cuts the jump short and is no obstacle. |
| 198 | A refused step no longer counts against a walk once the agent has come nearer to its goal. |
| 199 | An agent may cross ice by steering against its slide. It goes only as far as nothing beside the way is harmful or deep. |
| 200 | Refine 178. An agent drops two blocks only where it can climb back up or where there is too much ground for a pit. |
| 201 | Refine 195. An agent swims no closer than three blocks to a current or an open edge, because the sea may spill into a ravine. It looks for the way home on the map, not in its memory of the trip. |
| 202 | "Stop" and "continue" from the owner need no name. |
| 203 | Movement is tested on a copy of the real world as well as on made-up ground. The copy is private and never the live files. |
| 204 | The owner may ask to chart one side only. The directions come from the list of explorers in shared knowledge, not from the code. The side is seen from home. The side asked for last goes first, and other charting orders wait for it. |
| 205 | Farmland and dirt paths are ground, crossed with the same careful steering as ice. An agent never drops onto farmland, because a fall can trample it, and prefers a way around when that is as short. |
| 206 | Refine 195. Called from across the water, an agent swims over when no short way around is known, also to an owner in the water. After 20 seconds beside them, or for any order or danger, it makes for land. |
| 207 | An agent names water as the reason only when water is what stopped it nearest to the goal. Water seen from afar counts as water, not as unknown ground. |
| 208 | The owner may send an agent straight to the sea. It makes one trip to the land it can reach first and back, whatever is left to chart. |
| 209 | Refine 206. An agent leaves the water only where it can walk on from the bank, and swims away from a ledge that leads nowhere. Land across even narrow water or up a cliff is not land it can walk to. |
| 210 | Refine 195. Out on the water an agent makes only for land that water leads to, not for the nearest land on the map. After four legs without getting nearer it turns back, and then goes ashore anywhere. |
| 211 | Crops are data: the block, the age at which it is ripe, its seed and soil, or how much of the stalk stays. An agent cuts only ripe plants, plants bare farmland again and leaves the foot of sugar cane standing. It works only on fields near home, and stores the harvest and spare seeds there. |
| 212 | Farm work is asked for, one round at a time. Seeds come from the chests at home when a field is bare. He does not make farmland, since that needs a hoe. The last sentence is superseded by 236. |
| 213 | A log set in the ground or cut down to its last block is floor. A standing trunk is not. |
| 214 | A bare place in a field belongs to the plant within three blocks of it, else to any crop there is seed for. Refined by 236. |
| 215 | With a home and no orders, an agent makes itself useful. The planner proposes only from what is already known: put surplus away, look after the farm, replace a missing tool, refill a low stock. Kinds, order, stocks and pauses are data. Nothing is chosen that digs up the ground around home. |
| 216 | Work an agent chose itself ends at once for any order. After “stop” it waits until it is told to continue. The adapter's limit stays: five pieces of work without a word from the owner. |
| 217 | The session command that brings an agent into the world is called `join`. |
| 218 | Refine 213. The world is walkable unless known to do harm. Knowledge names the few blocks that hurt, trap or carry an agent away, not the ones it may use. Any other whole block is floor, and anything without a body can be walked through. |
| 219 | Refine 190. Farmland, slabs and other solid ground beside the way do not slow an agent. A route over mixed ground is walked in one go. |
| 220 | Every recipe of the game that needs only things an agent can gather, grow or find is in the mechanics JSON, checked against the game's own data. Things it can use but not fetch itself, such as leather or diamonds, are listed as found: it uses them when we have them and names them when we do not. |
| 221 | Refine 180. A goal may need a harvest. The planner then sends the agent to the field at home for it, and stops when nothing is ripe. |
| 222 | Pumpkins and melons are cut only from their own stem. One that was put somewhere is left alone. The ground beside a stem stays free for its fruit, and a stem is planted only where fruit has room. Seeds may come from a pumpkin or melon slice we have. |
| 223 | Orders are read more loosely: polite words are dropped, small spelling mistakes are forgiven and one line may hold several orders. The words still only select from known orders. A line with a refusal such as "don't" is never read loosely, and "stop" with anything after it means stop. |
| 224 | An order given during another one is carried out next. "Stop" also drops what is waiting. An unknown order is answered with the nearest known one, or with the thing the agent cannot make or get. |
| 225 | What is said to the agents and what they answer is kept in a private file on this machine, to look up misunderstandings. Other chat is not kept. |
| 226 | Refine 215. An agent also makes bread by itself when the material is there, before it goes out to refill a stock. |
| 227 | The planner reads the recipes the server announces at sign-in, so that data packs and server mods count without changes here. They add to shared knowledge for this session, pass the same checks, and are kept per world as private state. Where the server makes a known thing differently, the server is right. |
| 228 | Refine 227. The adapter crafts a recipe that is not in shared knowledge only when the server announced it, and confirms the exact change of the inventory as always. Recipes with unknown items are counted and left out, never guessed. What gives something back, and what is smelted or smithed, can only be looked up. |
| 229 | Wheat seeds come from wild grass, named in the mechanics JSON. An agent looks for them on request, when a field stays bare after everything ripe is cut and the chests hold none, or as a low stock to refill when there is a farm. |
| 230 | Refine 227. The keeper owns the recipe book and answers questions about recipes and stock. The planner only plans with it. Stock is answered from the last look into the chests, without a walk. |
| 231 | A thunderstorm counts as night. In `experiment_003` the clock is stopped at morning, and every attack came with a storm. |
| 232 | Before digging in, an agent with a bed puts it down, tries to sleep and takes it back. Everybody asleep ends the night or the storm. If others stay up, it digs in as before. Refines the shelter rule. |
| 233 | Nobody runs from what flies. The agent takes shelter from it, or waits for it with its weapon. A creeper is hit once, only when there is no way past it, because the blow throws it back. Refines 166. |
| 234 | Trees are planted in rows near home, away from fields and buildings, up to a fixed number. Saplings are picked up or taken from the chest. |
| 235 | The keeper notes places the owner names, per world, in the private sites file. A name means one place within 32 blocks. The position is where the owner stands, or the numbers given. |
| 236 | A crop that grows nowhere near home gets a field of its own: a square around a water hole, tilled only as far as there are seeds and made bigger later. Nothing else is planted in it. Refines the rule that a bare place belongs to the plant next to it. |
| 237 | What depends on the server's timing, such as beds, buckets and tilling, is also tried on a private vanilla server before it is called done. The simulation accepted a bed that the game refused. |
| 238 | The owner's position is used up to 128 blocks away for place notes only. Walking, swimming and fleeing keep 64. The note distance is a policy setting with a hard limit of 160. |
| 239 | On “harvest the tree farm”, only trees on the farm's grid that grew by themselves are cut: a lone trunk on soil with leaves nobody placed. A new sapling goes into the same spot at once. |
| 240 | An agent with nothing to do keeps finding its own work after a minute, also after “come home”. The owner wants the world to look alive. |
| 241 | One order may ask for up to 16 of an item, instead of 4. The limit on actions for each order stays, so a large order may stop part way. Refines decision 154. |
| 242 | Wood comes from the grown trees of the tree farm first, when the map shows any. A wild tree is searched for only after that. |
| 243 | After an idea of his own came to nothing, an agent waits twice as long before trying it again, up to a day. |
| 244 | When every chest at home is full, or there is none, he makes another one, but never from the goods he brings. |
| 245 | Settles how 074 and 119 fit together. “Stop” ends the work at once and sets the order aside. It is taken up again only when the owner says so. After danger, a night or a restart without a “stop”, work goes on by itself. See 179 and 216. |
| 246 | Settles how 042–045 and 071–073 fit together. A new role combines existing skills and brings no permissions. Those come only from the private authorization file. See 159 and 160. |
| 247 | Settles 130–132. Identity, reasoning and presence are separate: several agents can share one body, and most have none. Adam is the first with a body. See 142, 143 and 170. |
| 248 | Settles 126 and 127. Python uses asyncio for everything that runs at the same time. Measure before adding another way. |
| 249 | Adam works in the mine the owner made and named, and does not start one. He never digs the floor out of a way someone can walk on. |
| 250 | In the mine, ore in sight comes first, then straight tunnels two high to the side of the stairs. A tunnel that meets lava, water, a cave or loose ground is closed for good. Torches hang on the side walls, and no tunnel begins where one already hangs. |
| 251 | He goes mining by himself only after he has come back safely from a trip the owner asked for. |
| 252 | Own work takes turns: what was done longest ago comes first. Tidying up, missing tools and food when there is none do not wait. Refines 216. |
| 253 | Cobblestone and similar rubble is kept until the bag is full and then dropped for something better. |
| 254 | With something hostile after him in the mine he runs up the stairs without stopping, unless he can win. Reach is measured to the nearest point of a mob, as in the game. Refines 166. |
| 255 | Pickaxes are not used on dirt, gravel, clay and other soft ground. He takes a shovel, or digs by hand. |
| 256 | Light in the mine is measured along the way he walks, not through rock. Without torches he goes home as soon as it is dark around him. |
| 257 | After a first safe trip he makes one small room in the mine, three by three blocks off the stairs, with a double chest, a furnace and a crafting table. He brings these from home and never searches for the materials. |
| 258 | The room holds a quarter of all our logs, coal and charcoal, a stack of each at most. Each trip tops it up. |
| 259 | The furnace in the mine is left burning. He takes out what is done on the next visit. Eight pieces of coal stay for torches. |
| 260 | Pickaxes of diamond or better are used only on ore that nothing cheaper in the bag can break. |
| 261 | He digs through sand and gravel. He stands one step back and takes what comes down until nothing does, up to 12 blocks. The whole heap is judged first: water, lava or a cave beside it still ends the tunnel. He walks on sand and gravel when something firm is under it. Ore with gravel on top stays. |
| 262 | When sand or gravel covers his head he digs himself free at once, whatever he was doing. |
| 263 | An order for iron, coal or copper sends him to the mine first, and he comes home as soon as he has enough. He searches the land only without a mine, or when the trip found none. |
| 264 | An order from the owner goes before an old order that he took up again by himself. The old one stays open and follows later. |
| 265 | When the stairs have no room for a new tunnel at the wanted height, tunnels there are made longer, up to 48 blocks. Then they get branches of up to 24 blocks to both sides, with three blocks of rock between them. Branches have no branches. They keep away from other ways, the room and spawners. |
| 266 | Ore he cannot see from where he stands is tried from up to three places before he gives it up. |
| 267 | Charcoal counts as coal, for stocks and for torches. With fewer than 8 of both at home he makes charcoal from logs, and fells his own trees for it when logs are short. By himself he does not go looking for other trees. In the mining room logs become charcoal when fewer than 8 pieces of fuel are left. Eight logs always stay there. |
| 268 | With fewer than four free places in his bag he empties it into the chests at home before a job, if he is within 32 blocks. A chest he finds gone is forgotten with its contents. From a chest, a bed or a slab he steps down before anything else. |
| 269 | Iron pickaxes and better are kept for ore that nothing cheaper in the bag can break. Ordinary rock gets a stone one, also when that means going home for another. When he knows of ore that was too hard, he takes the better pickaxe named in the policy along, or has it made from what is at home. Refines 260. |
| 270 | Ore he gave up on gets another chance on later trips, three in all. Ore too hard for him waits for a better pickaxe. What water, lava, a cave or loose ground protects stays. |
| 271 | The floor of a hole that ore left behind may be dug, when nobody can walk to it and he does not stand in it. Any other floor stays. |
| 272 | He goes up and down in one go, on hills as well as in the mine, and stops on the next block when called or when a mob comes. Where that is not safe he takes the steps one by one. |
| 273 | When no way leads on and he is in a hole of at most 48 places in open ground, he cuts up to six steps out of it. He cuts only natural ground, by day, and nothing under a roof. |
| 274 | Ore in a floor or a step may go, when he carries rubble to close the hole. He puts it in at once, before anything else except danger. Four pieces stay in the bag for that. Refines 249 and 271. |
| 275 | At the wanted height he digs across a finished tunnel first, then a new one off the stairs, and makes old ones longer last. Refines 265. |
| 276 | The light level decides about a torch: he hangs one at level 1 or less, before monsters can appear at 0. The server does not report changes, so he works the level out from the torches around, as the game does. Refines 256. |
| 277 | The owner's rule for what we share: by himself he takes a quarter of it, a stack at most. A tool or weapon he makes by himself only when there is material for three. With less he asks, once a day, and an order is the answer. What the owner orders needs no asking. So far it covers the supplies for the mining room, the stone pickaxe, the iron sword and the pickaxe for hard ore. |
| 278 | In the mine he stays near the height he came for. A tunnel begun elsewhere waits, common ore he did not come for is worth 24 steps, and he looks into the mining room only when it is that close, or on the way home. What he came for goes before other ore. Refines 250. |
| 279 | For a trip he takes the stone pickaxes we have, worn ones too, before he makes one. He takes up to 16 cobblestone along when there is ore in the floors, never more than a quarter of ours. |
| 280 | When he leaves the mine, the room keeps a quarter of all our coal and charcoal, a stack at most, and the rest goes home. Before that it kept up to a stack, and the chests at home stayed short. Refines 258. |
| 281 | “Go coal mining” names what the trip is for: coal, iron or copper. |
| 282 | On a trip he keeps enough actions back to reach the mining room from where he is and see to it, out of what is left for the mine and for the whole order. |
| 283 | A message too long for one chat line is sent as several, split between words. Nothing is cut off. |
| 284 | Pickaxes and shovels of iron or cheaper are used until they break, the most worn first. Diamond ones and better are put aside with 100 uses left, so that they can be mended. Enchanted ones are never used in the mine. Refines 269 and 279. |
| 285 | From a chest he takes the most worn tools first, and in one go no more than the trip needs. He starts for home with 8 uses left in all his cheap pickaxes together. |
| 286 | What someone may want to tune is data: which tools he uses, how long he waits, how far he goes out of his way. Facts of the game, such as what a fuel smelts, are in the mechanics. Safety limits stay in code. Refines 151 and 162. |
| 287 | Packages depend on each other in one direction only: core, Minecraft knowledge, Minecraft decisions, connection. A test checks it. What knows no game belongs in the core, so that modded Minecraft and a second game can be added beside what is there. |
| 288 | When a tool breaks he waits until the server has told him before he digs on. Otherwise the next block stays and he walks into it. A tunnel that ended for no known reason is tried again on the next trip. Refines 284. |
| 289 | A base is described in three layers: what every base has, home included, what every outpost adds, and what a mining outpost adds. |
| 290 | What is short is counted over home and the outposts. What can be used at home counts only what lies there. |
| 291 | A language model may be asked which job comes next, in suggest-only mode: the rules decide and act, its answer is written down beside theirs with what came of the job. Letting it decide needs a comparison first, and the owner's word. |
| 292 | A model only chooses from the list of jobs the rules allow. It never sees or starts single actions. Pressing jobs, such as food when there is none, are not put to it. A slow, absent or senseless model changes nothing. |
| 293 | Which model runs where is a private setting of the machine (`config/inference.json`). Without it no model is asked. |
| 294 | At night and in storms he closes himself in above ground, behind loose blocks he carries, and takes them back afterwards. He digs down only without blocks or without a place for them. A pillar was not chosen: skeletons, spiders and phantoms reach him there. |
| 295 | He leaves crops, torches, doors and the owner's walls alone when he closes himself in, and only takes away blocks he remembers placing. |
| 296 | Use the model another program on the machine already has loaded, with none of our own load settings, so that Ollama does not swap models. Here that is `qwen2.5:3b`. |
| 297 | Each agent has files of its own for orders, own work, explorers, the chart and its shelter. Map, home, places, plots, recipes, chests and the mine belong to the world and are shared. Adam keeps the old file names. |
| 298 | Shared files are replaced as a whole, and changed under a lock. Two views of the same land are joined: the later one counts, and things seen by either stay unless one found them gone. |
| 299 | One agent at a time works in the mine or on one kind of crop. Whoever comes second leaves it alone. The system frees such a claim when a session ends. |
| 300 | One agent leads (`council.leads`) and answers for Caesar and Hermione. Every agent answers to their own name and those of their own explorers. |
| 301 | What an agent does by themselves is the list `initiative.priority` in their agent file. Eve tidies up, smelts, presses, sorts, explores, helps on the farm and makes tools. |
| 302 | Agents jump into water from any height and from any surface, treetops included. Not into a gully: down there must be a bank with a way on, or at least 400 blocks of open water. They step down at most three blocks at a time to get to an edge, may pass through vines, and leave out water with a current, magma or anything solid in the way. |
| 303 | Up to `mine.crew` agents (2) work in the mine at once, which refines 299. Each claims a height, with a tunnel's distance above and below it, and by themselves an ore. One at a time uses or builds the mining room. The others wait there for a minute at most. An order from the owner may send both for the same ore. |
| 304 | Agents in the mine join their maps every few seconds. What either added or removed holds. What is too hard is each agent's own judgement, because it depends on the pickaxe they carry. |
| 305 | Side tunnels also leave a tunnel that ended early, up to two blocks before its end. An ore is only looked for within `mine.reach` of its height, or as near to it as the stairs come. When nothing is left there they do not go by themselves. |
| 306 | At the end of a trip everything the mining room has no use for goes home. Fuel, logs, planks, stations and what `mine.room.keeps` names stay. |
| 307 | A chest placed at home joins a single one that stands there, when there is room beside it. He places it from the front, because two chests join only when they face the same way. |
| 308 | An order that waited its turn gets a fresh number of actions. It counts as one of the five renewals the adapter allows before the owner speaks again. |
| 309 | Tunnels off the stairs may be 96 blocks long, and an ore is looked for up to 20 blocks from its height. Refines 265 and 305. |
| 310 | What there is a lot of is pressed into blocks, by order of the keeper of records. Every count of what we have takes a block for the nine things in it. From one stack on all of it is pressed, as less than a stack takes up one slot either way. |
| 311 | A farm round begins with the crop that has waited longest. A round that brought something in counts as done, also when it ran out of actions. |
| 312 | Whoever finds no way on from a tree cuts the leaves underfoot and drops, by day. They first walk over the crown to a place where the fall does not hurt, if there is one. A fall is five blocks at most and leaves at least 10 health. Leaves placed by somebody and the trunk stay. Refines 302. |
| 313 | Hermione gets a house elf, the explorers get fairies, and each personality under test gets a person. Elf and people are agents who act through a player's body, with the same limits as Adam. Fairies only show who speaks and where to go. Refines 170, 174 and 185. |
| 314 | Mods that run on the server alone and add no blocks or items may be used before 019 is done. This is an exception to 006. Decision 129 stays: what runs on such a server is no vanilla experiment. |
| 315 | Bodies are tried in a copy of the owner's world on a server of its own. The real world moves over only when the owner says so. |
| 316 | What fills `chests.own` stacks (16) gets a double chest of its own, by order of the keeper of records. The chest is remembered for that one thing: it goes there first, and nothing else goes in. Such chests count as home wherever they stand. What is dug goes on the way to the mine, but `chests.clear` blocks off its entrance. What grows goes beside its field, or home when the field is close. |
| 317 | A session notes in `talk.jsonl` why it ended. |
| 318 | The owner's signs say what a chest is for: the name of one item, `private` or `unsorted`. They go before the keeper's own plan. A sign on a side, on top or on the wall above counts, and one covers both halves. If two signs disagree, private wins. The words are policy data (`signs`). No chest is private without such a sign. |
| 319 | The adapter itself refuses to open a private chest, whatever the plan says, and nothing is placed beside one. A sign counts from the first time an agent comes near it. |
| 320 | For a double chest an agent first looks over all the ground within 12 blocks and then walks to the nearest place that will do, but never where a pumpkin or melon would grow. |
| 321 | An agent held on a ripe pumpkin or melon by the stems around it picks it to get down. The same when one grows in the place where he stands. |
| 322 | A sign may name groups and several things (extends 318). The groups are policy data (`signs.groups`). Which items are blocks, food or other things, and how high they stack, is in the mechanics (`kinds`, `stacks`) and tested against the game's own data. An item counts with the block it is pressed into. |
| 323 | A thing goes to the chest with room that is kept for the fewest kinds of things. It is moved there from chests for everything, however little it is, and from a chest for more things. By herself Hermione orders that from one stack on. Work that brings nothing nearer to its place is not repeated. |
| 324 | Before an agent makes a chest for one thing he uses an empty double chest without a sign. When something he fetches is gone, he plans again with what is left at home and never looks for wood outside for a chest. |
| 325 | Chests may stand on each other. Only a solid block that fills its whole place keeps the chest below shut. From the ground he reaches the fifth one. Higher ones need a floor or steps to stand on. |
| 326 | A sign that names a thing or a group goes before the keeper's own plan, and what lies in a chest of hers is moved there. Signs for whole kinds (`blocks`, `non blocks`, `food`) come after her plan. A planned chest that is empty and not needed any more is given up (refines 318 and 323). |
| 327 | When the chests are sorted, what has no place of its own goes from chests without a sign into the one marked `unsorted`, while that has room. |
| 328 | Empty chests without a sign are picked up and stored, with a sort or when asked. Not those in a pile, planned for something, with a sign nobody can read, or first seen less than `chests.settled` minutes (10) ago, so that the owner has time for a sign. For loose things at least `chests.reserve` slots (9) stay free. The adapter looks into the chest itself right before. |
| 329 | "Empty the mining room" sends one agent down only to fetch what was mined: ore, ingots, finds, and coal above the share that stays. Wood, torches, tools and furniture stay for the next trip. |
| 330 | A session reads the journal once, before it signs in, and after that only what is new. If the adapter signs out because the planner was silent for too long, the agent signs in again and goes on with the order. |
| 331 | Agents hang signs on the chests they keep for one thing. From then on the sign decides, as if the owner had put it there. They never write `private`, and never touch a chest that has a sign already. |
| 332 | When every chest with the same sign is full, the next sort puts up another double chest near it with the same sign, also for `unsorted`. Without wood for a sign or a level place he says so and goes on. |
| 333 | `stone` on a sign means the group `stones`, because that is what people mean by it. |
| 334 | Pumpkins and melons count as `plants`, by order of the owner (2026-12-29). Carved pumpkins and lanterns stay with the blocks. |
| 335 | Dirt or grass inside the rectangle of a field is taken for trampled, when at least 85 % of the field is still farmland, water is near enough and one of its plants stands close by. It is hoed and planted with the next farm work. Ground within two blocks of a stem is left alone, because fruit needs it. |
| 336 | Agents leave a hiding hole straight up, with a block under their feet at every jump, so that the hole is filled. Without enough blocks, or where it is not safe above, they cut steps as before. |
| 337 | A sign is also understood when a word that is one in the game is split, as in `Beet root seeds` or `cobble stone`. |
| 338 | Harvest is picked up across the whole field, by its own count of `farm.glean`, and the last `farm.spare` steps of a trip are kept for it. Trampled ground is looked for again on every step in the field. |
| 339 | All agents share a note of who works on the farm or the trees, when it was done and what is left, also when the owner gave the order. While somebody is at the farm, or has just done it, nobody else is sent there. |
| 340 | Home has satellites: named places whose name says what they are for, such as `tree farm`, `beet farm`, `wheat and beet farm` or `farm` for every crop. They are named by a sign that stands by itself, or by telling Hermione “this is the beet farm”. A place named by a sign lasts as long as the sign. Trees are planted at the tree farm, new fields are laid out at their farm, and open ground close to a named farm is only for its crops. Mine entrance and home entrance are only remembered for now. Chests stay at home. |
| 341 | Whoever places, stores or plants asks the server afterwards what is in his bag. When no answer comes within three seconds he goes on and looks at the block itself. On 2026-12-29 Adam waited 20 seconds for one in a storm, his session ended, and four blocks of an unfinished hut were left standing. |
| 342 | Looking after the tree farm means cutting first and planting afterwards. Close to the place named for trees (16 blocks) trees that grew by themselves are cut as well, so that a farm can be made in a forest. The saplings go where those trees stood, and what is left of them on open ground, which needs two free blocks around it instead of three. Without a named place he looks after the rows near home. Caesar gives the tree farm its turn, also when there are no saplings in store. It rests for 45 minutes afterwards, because trees planted live on 2026-12-29 were grown after half an hour. |
| 343 | A pumpkin or melon without a stem is harvested when it lies on natural ground in a patch of its kind, because its stem was trampled. In a patch whose stems stand like the squares of one colour on a chessboard, the places that were trampled are hoed and planted again. Those places are for no other crop. Nobody walks over fruit any more: whoever comes down from it may land on the field. Fruit that somebody put elsewhere is left alone. |
| 344 | Every word on a sign that means something stands in `knowledge/minecraft/policy.json`: `signs` for chests, `satellites` for places. New words need no code. What Hermione cannot read at a chest, or on a sign that speaks of a farm, trees or an entrance, she says once, and it is kept in the talk log, so that the words can be added. |
| 345 | Before he cuts trees he takes an axe from the chest, or makes a stone one when everything for it is there. He never cuts a tree to get the axe, and without one he cuts by hand as before. |
| 346 | When there is no place for a shelter where he stands, such as in the middle of a field, he walks to the nearest level open ground on the map, up to 32 blocks away and three times at most, before he says that he found none. On 2026-12-29 Eve stood in the pumpkin patch through a storm and fought phantoms instead. |
| 347 | For coal he digs at height 52, not 44, because there is most of it from 48 to 63 and water stops the tunnels at 44. Side tunnels may be 48 blocks long instead of 24, and finished ones grow. On 2026-12-29 no tunnel was left for coal on the real map. With this there are 35, up to 840 blocks. |
| 348 | For diamonds and redstone he digs the stairs deeper, down to height -52 (now -58, see 409), a step at a time from the end of the main way down. Every block is checked for water, lava and caves before it goes. Where that stops him he goes on from another step, eight times in all. He goes for them by himself only with an iron pickaxe, or enough iron for three. |
| 349 | "Go spelunking" sends him to the caverns. He goes to the nearest part nobody has seen, lights it, and takes the ore in sight. When all is seen he breaks through where a tunnel had ended at a cave. He stays 16 blocks away from spawners. Until it has been seen live, Caesar does not propose it. |
| 350 | For the caverns he needs a sword, and puts on the armour there is. He makes iron armour only when there is iron for three of a piece. |
| 351 | What would fall into a cave when dug stays, until he can take it from the other side. For rare ore that holds for open space beside it as well. |
| 352 | Spawners are noticed from 32 blocks, because they wake at 16. Hermione says where one is, and nobody goes within 16 blocks of it in the mine. |
| 353 | A cave spider poisons, so he fights one only when it is alone and he has at least 18 health. In the mine he waits until the poison has passed before he goes on. |
| 354 | Running from a monster does not end a trip to the caverns. Once it is quiet and he is well enough he goes on, up to three times, and on that trip stays 8 blocks away from where the monster was. |
| 355 | In the mine he charges a lone skeleton when he wears at least three pieces of iron armour or better and has at least 18 health (16 until 2026-12-30). He breaks off below 10. Creepers he still runs from. |
| 356 | Ordinary mining trips stay out of natural caves, and leave the ore in them and the tunnels beyond them alone. Only a trip to the caverns goes in. His own stairs and tunnels do not count as caves. |
| 357 | The mine map keeps the steps that cannot be climbed, for example under a low ceiling, and forgets places whose floor or room has gone. Both come from every look around and stay between trips. |
| 358 | Caves are taken the owner's way. He looks from the mouth of the tunnel and stays out when there is a creeper or more than one other monster. One monster he fights, an archer only from close by. Then he backs into the narrow way, waits until he is well, and lights before he mines. Only caves down to 32 blocks below the entrance count (`mine.caves`), so the large one at (-140, 5, -640) is left alone. Driven out on two trips, he marks the cave as dangerous and says so. |
| 359 | With too much behind him he closes the way with cobblestone and takes 16 along for that. A side tunnel stays closed for the rest of that trip and opens again on a later one to the caverns. The main way down he closes only when something is after him, also when he cannot see it from the stairs; the map remembers it, and the next trip, whoever goes, digs it open. |
| 360 | After an emergency sign-out the session ends. It no longer signs in again at once with the monster still there. Spiders count as dangerous underground by day as well. |
| 361 | "Make iron armor" makes each missing piece and puts it on. "Sort" sorts the chests and "farm wood" fells trees. |
| 362 | A spawner is no danger once every spot where it can put a monster has light level 8 or more (`mine.caves.lit`). From 30 blocks he can tell. When it goes dark again he keeps away again, and one that is gone is forgotten. On a trip to the caverns ore beside a cave he may enter is worth any way. |
| 363 | He looks for ore just below the surface of a block and not 5 cm inside it. Right beside a wall he now sees ore up to 16 blocks along it, and no longer only 5. Hermione only names ore that is more than 16 steps away. |
| 364 | A block that opens, such as a furnace or a chest, he only builds against while sneaking. A window that opened by mistake is closed before the next thing he does. With one open he can take nothing in hand, no block, no bed and no sword. |
| 365 | When he is leaving the caverns because he has seen all, and learns on the way out that there is more, he turns back. That happens when a spawner has been lit since he last saw it. |
| 366 | Caves may now be up to 40 blocks below the entrance of the mine, and no longer 32 (owner, 2026-12-30). The big cave near home was seen as far as he could reach, on three trips without harm. |
| 367 | Whoever is cut short while digging stands past the end of his map. At the next start, and before every order, he looks around and joins that place to the mine again. On 2026-12-30 Adam was signed out in a tunnel at height -52 and then looked for a way over the water. |
| 368 | Refine 366. Caves may be up to 80 blocks below the entrance of the mine (owner, 2026-12-30). That includes the large cave at (-140, 5, -640), where both signed out badly hurt before there were rules for caves. |
| 369 | Raw metal is smelted at home, up to a stack in each furnace, while the agent does other work (owner, 2026-12-30). Iron comes first, then gold, then copper. Blocks of raw metal and coal are opened for it, and 64 coal always stay for torches. Hermione keeps count, Caesar hands it out like other work, and what is in the furnaces is written down for all agents. "Smelt copper" means all of it, "smelt 16 copper" only those. |
| 370 | There are up to four furnaces at home. The agent makes the missing ones out of cobblestone when there is metal for them. Where there are several, one always stays free for cooking. |
| 371 | Refine 182 and 192. In a furnace at home the agent takes out only what he expects to find there by his own notes. When anything else is in it, he leaves it alone. |
| 372 | Refine the first chest rule (2026-12-28). A stack of iron, gold and copper ingots each stays loose for tools and armour, and only what is above that is pressed into blocks. |
| 373 | Before a trip to the mine the agent puts ore, ingots, diamonds and the like into the chests at home. |
| 374 | An agent who died in an earlier session gets up again when he is started anew, and has lost what he carried. A death still ends the session it happens in. |
| 375 | An agent does not open his shelter while a creeper stands right outside. He says so once and waits until it is gone. |
| 376 | A pickaxe does not count as a weapon when an agent gets ready for the mine or the caves. He takes or makes a sword, and the stones to close holes with are packed last. |
| 377 | Agents set goals of their own beside the daily work, one at a time, kept between sessions. First three: iron armor and a sword, chests in place of those lost, and land not seen yet. The goal takes turns with the work Caesar proposes (`goals.chores`). An order, food, tidying up and a missing tool go first. |
| 378 | Which goal is dearest differs by agent (`goals.order`): Adam's is armor, Eve's is new land. A goal is only chosen when something can be done about it. After three goes in a row without progress it is put aside for a day, with the reason. The owner can ask for it, have one chosen, or have it dropped. |
| 379 | Rules choose the goals for now. The model agreed with the rules in 21 of 113 choices of work, less than by chance (about 34), and often gave wrong reasons. It decides nothing until a model does better in a comparison (291). |
| 380 | Asked what they are doing, agents also name work they chose themselves, not only orders. |
| 381 | An agent who signs out to stay alive says where, so that the owner can go there or knows what waits. |
| 382 | In the mine, someone on the run does not stop when hit. They run on level ground, around corners and down steps, and need not line up at the end of a stretch. Only a monster ahead or a way that is not safe stops them. |
| 383 | After signing out nearly dead in the mine, an agent does not go back there by themselves. The order waits until the owner says “continue”, and they say so when they are back. |
| 384 | A field laid out for one crop may grow as far as its water reaches, four blocks from the middle. While most of what grows there is that crop, all of it belongs to it. Another crop there is cut when ripe, and not planted again. |
| 385 | Diamond gear is a goal of its own after iron armor, and what belongs to it follows from what the agent does. Adam, who mines, wants a pickaxe, a sword and full armor, in that order (29 diamonds). Eve, who explores, wants a sword (2). They use what is in the chests first, and only one who may mine by himself goes for more. |
| 386 | Diamond and netherite armor takes the place of lesser armor an agent wears. Otherwise he keeps what he has on, and enchanted armor always stays on. |
| 387 | For himself an agent makes a piece of diamond gear only when it costs at most a quarter of our diamonds, as with what we share (277). The owner asked for this on 2026-12-31. For iron it stays enough for three. |
| 388 | Tools go before armor. An agent saves diamonds for the first tool that is missing, and makes nothing else of them for himself until he has it (owner, 2026-12-31). |
| 389 | Work an agent chose himself goes on until he is told to stop (owner, 2026-12-31). Danger, night, hunger and the 300 actions for each piece of work limit it as before. Orders he takes up again by himself stay limited to five for each heard message. When those are used up, his own work goes on. Refines 179 and 216. |
| 390 | In a mine the way out is on the map of the mine. When a monster is knocked back and the way up is free, he stops fighting and runs, unless he is sure to win. A blow while he lines up on a step does not stop him. |
| 391 | A lost chest counts as replaced when another one is put up. One that was moved within an hour is not a new one, and empty ones that were tidied away are not missed. |
| 392 | A goal that nothing more can be done about is put aside at once, not after three tries. |
| 393 | Chests get a room of their own, the closet (owner, 2026-12-31). The owner builds it. Adam and Eve put up the chests there and hang signs on them, named after what lies in the chests outside, in a fixed order, and move the things in. Hermione keeps the plan. |
| 394 | Hermione stands above Adam and Eve, and each of them leads in fields of their own. The explorers belong to Adam or Eve, the house elves to Hermione. `docs/hierarchy.md` shows it (owner, 2026-12-31). |
| 395 | What an explorer says in the chat begins with a call in honor of “Hey! Listen!”, one for each (owner, 2026-12-31). It stands in the file of the explorer as `requests.hail`. |
| 396 | Caesar decides how far an agent goes, in steps, for exploring, for tunnels and for caves (owner, 2026-12-31). A wider step opens only when the last one has nothing left to offer, the next one has something, and the equipment is good enough. For an hour after nearly dying nothing gets wider. The first step is the limit for everybody as before. `ranges` in the policy holds the others, and every agent has steps of its own. |
| 397 | Hermione judges the equipment: wood, stone, iron, diamond (owner, 2026-12-31). Each level takes all pieces of the lower ones, and better pieces count. `tiers` in the policy says which. Caesar goes by it. That she also decides when the team moves up to the next material is planned. |
| 398 | Agents may take down signs outside and pick up the chests there once their things are in the closet, also signs the owner put up (owner, 2026-12-31). Private chests stay as they are. In the closet chests stand with a free place between them, up to three high. |
| 399 | Adam and Eve run on the server side, as services next to the Minecraft server (owner, 2026-12-31). They act through player accounts as before, with the same limits. A service never starts the server, does not come back by itself after an agent left to stay alive, and gives way when somebody else signs in with the account. |
| 400 | Changes go into JSON where possible, so that nobody has to restart the agents (owner, 2026-12-31). A running agent takes over changed files between two pieces of work and says so. Files that do not pass the checks are refused as a whole. |
| 401 | The steps for exploring, tunnels and caves have limits in the code too: 1200, 160 and 110 blocks. JSON cannot raise them. Refines 154 and 396. |
| 402 | Agents go through a door only at the closet. They close it behind them, and do not stay inside when their work there is done. Everywhere else a door counts as a wall. |
| 403 | A complete closet takes the place of the other chests within `home.radius`: their signs count no more, except private ones and those nobody understands. No chest is added outside while there is a closet (see 407); what fits nowhere stays there. |
| 404 | Work that takes more actions than one order allows is done in stages, each with a new allowance. Setting up the closet ended the session before that (2026-12-31). |
| 405 | A furnace with hoppers is known by the signs at its three chests, never by coordinates. It goes before furnaces filled by hand. What was put in counts as ours until it is fetched. Nothing else is put into these chests or tidied out of them, and they are not picked up. |
| 406 | Once the closet stands, no empty chest is kept elsewhere for loose things, and chests that are gone are not replaced: the closet took their place. |
| 407 | The closet grows by the rules that held before it: a chest that is full gets another one with the same sign, and what fills `chests.own` stacks gets one of its own (owner, 2026-12-31). New ones go on top of others, on those for the same things first, up to `closet.high`. |
| 408 | Minerals, soil and mob drops are kinds of their own on signs (owner, 2026-12-31). In the closet each gets a chest once its things fill `closet.least` slots among the unsorted ones. |
| 409 | Refine 348. For diamonds and redstone he now goes down to height -58, because most of them lie between -55 and -63. On a copy of the world there are almost twice as many diamonds around there as at -52 (95 to 51), and hardly any lava: the nearest to the stairs is 44 blocks to the north. Bedrock begins at -60. |
| 410 | An agent comes when the owner calls from up to 64 blocks away, and no longer only from 48. That is as far as the limits in the code allow (238). |
| 411 | "Follow me" means the same as "come here" for now: he walks over and does not go on following. |
| 412 | For food an agent goes first to the chests that had some when last opened, also through the door of the closet, and that even when very hungry. Before, he tried only the three nearest chests: on the night of 2026-12-31 Eve found nothing to eat two blocks from the closet. Refines 168 and 402. |
| 413 | Nobody goes on exploring hungry and with nothing to eat. He goes home first, as long as he can still walk there. |
| 414 | Getting ready for the mine and the way down are one stage of the work, and the digging is the next with an allowance of its own, once `mine.fresh` actions are used up. Refines 282 and 404. |
| 415 | While the other agent is at the chests, an agent who was ordered to do something there waits, up to `chests.patience` seconds. For work he chose himself he does not wait. |
| 416 | Of several pieces of land across the water the one goes first that he reaches soonest, walk and swim together, and not the one with the shortest swim. |
| 417 | What an agent would keep on him, such as a sword, he puts away only when the owner names it: "deposit iron sword". |
| 418 | On the way home over water an agent makes for a bank he can climb, before the foot of a cliff, and tries no place again where he could not get out. After six tries instead of four he gives up. Refines 209 and 210. |
| 419 | "Plant spruce" plants only that kind of tree. Dark oak he does not plant, because it takes four saplings in a square. |
| 420 | For the swim home 8 hunger and 10 health are enough, the limits of the adapter. The higher ones of `chart` hold for swimming out. On the night of 2026-12-31 Eve sat hungry on an island at (-747, 63, -1079), because they held for both. Refines 195 and 413. |
| 421 | Whoever finds a chest gone says where it stood and what was in it when last opened. |
| 422 | In the mine an agent reserves the ore he is going for, with everything in the same block of 8 by 8 by 8. Others look for something else meanwhile. |
| 423 | When danger cuts short something he makes by himself, he tries again after `initiative.every_minutes`, and each time twice as long after that. `rest_minutes` is for work that failed by itself. |
| 424 | Everything an agent says stands in JSON, with the reasons he gives: `requests.reasons`, and `requests.ends` for why digging stopped. The code goes by the key, never by the words. A test finds reasons written in the code. Single nouns filled into a sentence, such as "tree farm", are still in the code. |
| 425 | Numbers that are a matter of taste or tuning stand in `policy.json`, each with limits in the schema: how he walks and looks around in the mine, the closet, the furnaces, the banks he climbs, how alike misspelled words must be. Blocks that are facts of the game stand in the mechanics JSON. What stays in code: the ceilings of 177 and 401, directions and sizes of the game, and how far the adapter sees. Refines 400. |
| 426 | Water beside the way does not slow an agent: he stays on his own blocks, and can swim if something pushes him in. Lava, other hazards and drops that would hurt him still do. A hazard under solid ground counts for nothing. Refines 219. |
| 427 | Where an agent would stop three times or more on ten blocks, as on a winding way along water, he walks it in one go. The ground ahead is still checked at every tick. Over open ground he cuts corners as before. Running from danger stays as it was. Refines 272. |
| 428 | He goes through a door without ducking. That was only to hit the middle of it. |
| 429 | Whoever is in the closet and has to be elsewhere goes out through the door first, whatever the work is. |
| 430 | A pickaxe named in `mine.swift` (the diamond one) goes along on every trip to the mine and digs everything, rock as well, for speed and because it lasts (owner, 2027-01-01). Only an agent who has it among the gear he wants for himself takes it, which is Adam. With 100 uses left it is put aside for mending and the stone ones go on. Refines 269. |
| 431 | "Cook your food" cooks the raw food he carries, and when he carries none, what lies in the chests. One kind at a time, the one there is most of. |
| 432 | After eating he puts the rest of the food out of his hand. |
| 433 | When an agent stays out of a cave he says where it is (owner, 2027-01-01). |
| 434 | An order from the owner is always done to the end, however little somebody cares for the work. Only work they choose themselves gets a time by interest (owner, 2027-01-01). |
| 435 | For farming Adam has a medium interest and Eve a low one (owner, 2027-01-01). Interests use the scale from 0 to 1 of the files in `knowledge/personalities`. |
| 436 | What the owner makes an agent do counts later in how that agent feels about the owner (owner, 2027-01-01). It never changes whether an order is followed. |
| 437 | Each of the eight explorers has a fairy of its own colour: Magellan azure, Columbus amber, Cortes coral, Buzz lime, Bell mint, Baret violet, Coleman fuchsia, Ride pearl (`assets/fairies/colors.json`). |
| 438 | How long an agent keeps at work they chose themselves is worked out before they begin, by the questions in `knowledge/minecraft/timing.json`. Each kind of work has somebody who leads it, Caesar or Hermione, with the minutes they allow for a middling interest, and its own relevant questions: whether it was ordered, how much the agent cares for it, whether we are short of it, whether other work waits, whether the agent is hurt and how much daylight is left (owner, 2027-01-01). When the time is over, the piece in hand is finished, the yield is put away, and the rest stays open to everybody. From an interest of 0.9 on there is no limit. Making, fetching, smelting and putting away are short and only of use when finished, so they have none. |
| 439 | After exploring, or when the actions for it are used up, an agent goes home and stays for `rest_minutes` (45), because there is work too (owner, 2027-01-01). Something at the edge of the known land is always charted first. The same holds for their own goal to find new land. Such a trip is not kept as an order, or Caesar would send them out again a minute later. |
| 440 | When the owner calls an agent and only one of them is inside the closet, the agent goes through its door. Other doors he does not know yet. |
| 441 | The interests now: Adam 0.8 in mining, Eve 0.8 in exploring, 0.3 in mining and 0.2 in farming, and 0.5 in everything else. They stand in `knowledge/agents/<name>.json`, and the 0.5 in `policy.json`. |
| 442 | A step of the stairs that is gone is put back with rubble, also when somebody else took it. The agent looks on the map of the mine for the place where a single block joins the ways from here with those from the top, and only says so when the way out is open again. Going by what had changed since the last look missed a step with an opening beside it (Eve, 2027-01-01 10:20). |
| 443 | When an agent mines because they chose to, `timing.json` alone says how long: the minutes, and up to 360 actions (`work.mine.actions`) as a safeguard. The number of blocks for one trip does not end it then. The adapter allows 480 actions for one piece of work with the way there and back, 300 before. A trip the owner asks for keeps the usual size from `policy.json` (owner, 2027-01-01). |
| 444 | Refine 399. After signing out to stay alive, an agent comes back by themselves after 10 minutes, eats and gets well up to 18 health before any work of their own, and for 10 minutes at most. What the owner says is still done at once. After three times in a row without a quiet half hour in between they stay out, and also when somebody else uses the account then. The numbers stand under `comeback` in `policy.json`. It goes for the terminal and for the services (owner, 2027-01-01). |
| 445 | The way from agents that run scripts to agents that learn and decide comes first, in four milestones: learning from experience, deciding, discovering, and reasoning with a model (owner, 2027-01-01). Other wishes, such as the kitchen, the comparator and the quartz for it, serve as tests for them and are not written as scripts of their own. |
| 446 | An agent who has the same trouble three times at about the same spot tries something else they can do already: climb out, swim to land, step off the field, look again, walk to open ground, try another side, go home. Nothing is broken or dug for it, and every one of these keeps its own rules for danger. Whether it helped shows when the same work goes on without that trouble. What helped and what did not is kept for the kind of trouble, in one file for all agents of a world, so the next one does it at the first sign. When nothing helps they ask the owner once and leave it for an hour. The numbers and the list stand under `stuck` in `policy.json`, the thinking in `wits.py` (asked for on 2026-12-31). |
| 447 | An agent weighs what to do on their own: need, interest, experience, curiosity, how long ago it was, risk and effort, each from 0 to 1 and with a weight in `policy.json` under `deciding`. Before, they took turns, and interest and results played no part: 30 of 67 mining trips had brought none of the ore they were for. Food when there is none and the short jobs still come first. Every ore is a choice of its own. What is needed counts only as far as the work brings it, and old luck fades, by half every three hours. The choice, the reasons and what came of it are written to `decisions.jsonl`. `"mode": "turns"` brings the old way back without a restart. |
| 448 | After a piece of work an agent leaves that kind alone for a shorter time the more they like it: 20 minutes in the middle, 8 for Adam in the mine, 32 for Eve on the farm. Exploring and the tree farm keep their own rest. |
| 449 | The agents get the quartz themselves, every step of it: obsidian, portal, gear, the ore and the way back. The owner goes with them to the Nether (owner, 2027-01-01). The safety rules for the Nether still come before the first trip. |
| 450 | Asked for something that cannot be made yet, an agent works back to what is missing (`discovery.py`), says so, and tells where it comes from and what the way there takes. Ore the mine has is dug for first. The rest becomes a wish (`wishes/`) that lasts over restarts. |
| 451 | A wish goes before the goals of their own. As soon as something can be done for it, the thing itself or something on the way such as the flint and steel for the Nether, that becomes the goal. “Forget your orders” drops wishes too. |
| 452 | Where things come from that no work of the agents brings is in the game knowledge (`origins`), and the words and the gear for each place are in `policy.json` (`discovery`). Every such thing needs an origin, and a test checks it. |
| 453 | Past luck with an ore counts less the more we have of it. With full stores Adam had dug for coal twice in a row because coal is easy to find (2027-01-01). |
| 454 | The model keeps giving advice only and does not decide. In 20 short model days it was no better than weighing: 41% against 36% missing with the usual luck, and 42% for both when ore had run out. So few days cannot tell them apart. |
| 455 | Being told where quartz comes from is not what counts. Asked for a comparator, an agent has to work out and carry out the whole way by themselves, without a script (owner, 2027-01-01). |
| 456 | An agent has single skills, each with what it needs and what it brings about (`skills` in the game knowledge): fill a bucket, pour water on lava, dig obsidian, put up a frame, light it, go to the Nether. `means.py` links them backwards from the wish to what there is, over recipes and ore as well, and takes the way that costs least by distance, work and danger (`means` in `policy.json`). No way is written down anywhere. |
| 457 | The plan is not kept. It is worked out anew after every deed from what is in the chests and on the map, so a find, a restart or a closed way changes it. A place where something did not work is out for a day, and the next best way takes its turn. |
| 458 | Beside lava the rules are fixed, for it cannot be learned by trying: never stand or walk next to lava, pour only with the water between him and the lava or from a step higher, take the water back, and dig only what no lava, water or fire touches. |
| 459 | The agent chooses the place for the portal (owner, 2027-01-01): level natural ground 12 to 48 blocks from home, away from fields, chests, the mine and lava. |
| 460 | Whoever sees that it would be night before they are there and done goes the next morning instead. |
| 461 | The Nether is a world of its own. Nothing seen there goes onto the maps of the overworld, and night, home and the limit on how far an agent may go do not count there. The trip has limits of its own (`means.beyond` in `policy.json`): minutes, turns, health, and how often nothing may come of it. |
| 462 | In the Nether an agent plans every step before he takes it (`nether.cjs`): no lava or fire beside him, magma is taken out, a missing floor is laid with cobblestone, and ledges are only passed sneaking. Quartz with lava behind it stays where it is. |
| 463 | One golden piece of armor is worn there, because piglins leave its wearer alone. Anything better takes its place again at home. |
| 464 | He goes back to the portal when he has enough, is hurt or called, finds nothing, or the time is up. Whoever signs in while still in the Nether comes home first. |
| 465 | A trip that was called off says nothing about the place, so he goes again. Only when he found nothing is the Nether out for a day. When something drove him out it may still be there, so he waits 20 minutes (`means.beyond.rest`). He goes in only when he is well. |
| 466 | An open portal is never taken apart for its obsidian, whoever built it, and neither are the frames the agents have put up. |
| 467 | Whoever is interrupted on the way for something he was asked for, by a creeper for instance, goes on from where he is, once at each place. The chores at home wait until he is back. |
| 468 | New skills are tried on a private server with the same seed before they are installed. The simulator digs at once, so only the server showed that obsidian took 75 seconds instead of 9.4: the library lacks the speed of pickaxes for all ore that needs a better one. |
| 469 | Whoever is hungry with nothing to eat gets food without being told: from the chests, else baked from the wheat at home. When there is neither, only the farm is left as work of their own, and they bake as soon as there is wheat. Eve stood still for over two hours on 2027-01-02 with 79 bread in the chests. |
| 470 | Whoever is in the mine climbs out before walking home, also after signing in down there. Places on land that could not be reached on an earlier walk are tried again on the next exploration. |

## Earlier IDs

Each of these points to the decision that took its place.

- 001 → 091 Domain-independent agent core
- 004 → 011 Generalist starting class
- 005 → 013 Retain foundational skills
- 012 → 079 Identity independent of profession
- 024 → 111 Persistent workforce pool
- 046 → 106 Cross-world experience
- 059 → 079 Profession independent of personality
- 065 → 091 Common core across domains
- 083 → 090 Common access interfaces and metadata

063 covers research reproducibility and 117 specifies random seeds. 071 defines delegated authority and 080 reserves ultimate authority to the owner. Both pairs remain separate.
