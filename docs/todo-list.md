# AI agents · Roadmap

Original IDs trace the work to the review. They do not set execution order.

- [x] 015 Introduce specialization and delegation in vanilla. Caesar plans, Hermione keeps the stores and four explorers direct Adam, live since 2026-12-25.
- [ ] 016 Introduce RedstoneEngineer first among technical specialists (Edison).
- [ ] 017 Introduce Magician in modded Minecraft (Merlin).
- [ ] 018 Target current vanilla first, then vanilla 1.21.1. So far only 1.21.1 works. On 26.4.1 the first test client was dropped before it entered the world, with a signature mismatch. Try again with a newer client library.
- [ ] 019 Verify version independence before adding mods.
- [ ] 038 Introduce Warrior (Beowulf).
- [x] 039 Introduce LogisticsSpecialist (Hermione). Without a body for now: she checks the chests at home and says what is missing.
- [x] 052 Set up Mint as primary development host.
- [x] 053 Host a private dedicated Minecraft server on Mint.
- [ ] 054 Use Nobara as the primary GPU inference host.
- [ ] 057 Implement SJ, SP, NT and NF temperaments first.
- [ ] 060 Defer interaction styles and cognitive functions to later phases.

## Next

The order of work. Each line stands for open items further down. New wishes are added to the list first and then get their place here.

1. **From scripts to agents that learn and decide.** The four milestones below come before everything else (owner, 2027-01-01, decision 445). Other work, like the kitchen or the comparator, is chosen when it helps to reach them.
2. The closet: a room for all chests, with signs and a fixed order. Then the rest about chests: count them all, and make double ones.
3. See the open mining items of 2026-12-28 live, beside the other work.
4. Go spelunking: explore the caverns and take the ore there.
5. Walk on slabs and stairs.
6. Watch the owner and learn, first step: note what the owner plants, breaks and builds, and tell on request.
7. Places: walk to a named place, and keep away from marked dangers.
8. Bodies for the team: fairies, a house elf and people, on a modded copy of the world.
9. Settle in at home: the last open work under “Presence and home bases”.

## From scripts to agents that learn and decide

Proposed by ChatGPT and agreed with the owner on 2027-01-01. No new dependencies and no rewrite at one go. What counts is that Adam and Eve do better **without anybody changing the code or the settings in between**.

### 1. Learning from experience

Done when an agent changes the approach after a failure, and remembers after a restart what helped.

- [x] Notice it: the same trouble at the same spot, whatever the work. In the log up to 2027-01-01 the same one came 19, 17, 11, 10 and 9 times in a row, on land, in the mine and in the water.
- [x] Choose another safe thing they can do already, try it, and see whether the work goes on after it.
- [x] Remember what helped and what did not, for the kind of trouble and not for the spot.
- [x] Share it, so that the other one tries it first.
- [x] Ask the owner when nothing helps, once, instead of trying on and on.
- [x] Dangers are not learned by trying: lava, deep falls, fire and the like stay forbidden.
- [x] Shown in simulation with trouble that has no rule of its own: Eve's loop in the mine of 2027-01-01, where she said the same thing every minute. The restart and the other agent are shown in tests.
- [ ] Notice work that leads nowhere without any complaint, too, such as walking back and forth.
- [ ] Verify live: both get out of something nobody wrote a rule for.

### 2. Deciding

Done when an agent weighs what is possible by need, character, experience, risk and curiosity, instead of taking the first thing on the list.

- [ ] Take the decisions out of `live.py` (nearly 6000 lines), piece by piece, each time one is worked on. Being stuck is the first.
- [x] Give every possible job a value, and write down why one was chosen (decision 447). The weighing is in `deciding.py`, the motives in `motives.py`. They tell it when asked what they are doing.
- [ ] Have something small to do when everything rests. Eve did nothing from 12:46 to 13:01 on 2027-01-01, until the first rest was over. An agent also looks into the chests only when there is an idea already.
- [ ] The goals of their own still take turns with the daily work. Weigh them too.
- [ ] Choose where to dig by what the heights and directions have brought.
- [x] Compare with the fixed order in a model of the days (`scripts/compare_deciding.py`), 180 days that were not used for tuning. In Adam's stores 36% was missing with turns, 30% with the new rest times, 32% when choosing by chance and 21% with weighing, and where diamonds and copper had run out 58%, 56%, 45% and 37%. For Eve nothing changes in the stores, as she does not mine by herself. Chances and amounts in it are only close to what the log shows.
- [ ] Compare live: what the stores gain in a day, and how many trips are for nothing.

### 3. Discovering

Done when an agent makes a goal out of something they saw or were asked for, without an entry of its own in the settings.

- [x] Work backwards from a thing to what it takes: recipe, station, material, and where that comes from (decisions 450-452). Shown in simulation.
- [x] Say what is missing and where it comes from, keep it as a wish, and do what can be done for it. First test: the **comparator**. It takes 3 stone, 3 redstone torches and 1 quartz. Shown in simulation.
- [x] Link single skills to a way of one's own instead of a script (decisions 455-460). Shown in simulation, also on a copy of the real land: bucket, water, lava, 10 obsidian, portal built and lit near home.
  - [ ] Verify live: “make a comparator” ends with an open portal near home, without another word from the owner.
- [ ] Get **quartz**. It comes from the Nether only, so it is a goal with goals of its own. The agents do all of it, and the owner goes along to the Nether (decision 449):
  - [ ] Look in all chests and ask the owner first.
  - [x] 10 obsidian from a lava lake, flint and steel, and a portal at a place he chooses. Lava in the mine is not used yet.
  - [x] Get ready for the other side: food, one golden piece of armor so that piglins leave them alone, and blocks (decision 463).
  - [x] Know the Nether as a world of its own, with rules for lava, magma and falls (decisions 461, 462).
  - [x] Ghasts, hoglins and piglins: checked in simulation (decisions 463, 465).
  - [x] Go through, take the nearest quartz ore and come back (decisions 464, 465). Shown in simulation.
  - [ ] Verify live: quartz from the Nether, and the comparator made from it. The owner goes along.
- [ ] Find out what a **kitchen** needs from what its things do (cook, keep food, a table), and furnish a room the owner has built and named. Building rooms comes after that.
- [ ] More than one closet. Only the one nearest to home is used today.

### 4. Reasoning with a model

Done when a model's decisions are compared with the rules by what really came of them, in simulation.

- [ ] Where it stands: `qwen2.5:3b` chose the same as the rules in 48 of 210 cases, and by chance it would be about 63 (2027-01-01). That shows only that they differ, not who is right.
- [x] Play the same days with each, and compare the stores (`scripts/compare_deciding.py --model`). Twenty short days with `qwen2.5:3b` show no difference from weighing (decision 454).
- [ ] More days and other local models, at night when nobody plays. One short day takes about two minutes.
- [ ] Compare injuries too. The model days know no danger.

## Phase 0 execution order

- [x] Consolidate governance records and check original ID coverage.
- [x] Package the Python core and add local and CI tests.
- [x] Finish 052 by running scripts/setup.sh on Mint and checking the host report.
- [x] Verify Java 25 separately for 018. Preserve Java 21 for 1.21.1.
- [x] Verify the read-only status query against the running Mint server.
- [x] Confirm one authenticated external player on vanilla 1.21.1 in the lab.
- [x] Confirm distinct authenticated profiles for concurrent players.
- [x] Verify authenticated LAN access from Nobara for 053.
- [x] Restore the 053 baseline independently and verify its contents on Mint.
- [ ] Measure idle and active server load before scaling.
- [ ] Review local_ai before implementing the inference interface or 054.

## Controlled movement

- [x] Integrate the Mineflayer adapter with a Python command interface, configuration, ephemeral sign-in, player state and session metrics.
- [x] Add Node and cross-language tests to the CI workflow.
- [x] Verify stopping, cancellation and blocked routes in simulation.
- [x] Verify the integrated adapter on Mint. Inspect state, walk five blocks on level ground and settle within 0.25 block.
- [x] Verify the stop independently on the next login and record measured memory.

- [x] Test terrain classification and local route comparisons in isolation.
- [x] Verify two scans at the same position on Mint and review terracotta routes.

- [x] Verify two session inspections on Mint with one Microsoft prompt.

- [x] Verify a read-only survey on Mint against visible terrain and confirm position on reinspection.

- [x] Verify offline route previews on Mint for level ground and a water target.

- [x] Verify controlled navigation and independently inspect arrival on Mint.
- [ ] Evaluate OS credential storage for sign-in reuse across sessions.

- [x] Verify navigation after adding one bounded detour and confirm arrival on Mint.

- [x] Verify offline block recall, overlapping surveys and cross-survey planning on Mint.

- [x] Verify one-block climb and descent on Mint with independent arrival checks.
- [x] Verify offline elevation preview after a fresh survey.

## Task execution

- [x] Implement bounded task execution and test capability gates, prerequisites, cancellation and retries.
- [x] Verify offline travel from the recorded block on Mint with and without an unexpected obstacle.
- [x] Simulate a travel task across separate connections with a detour and verified arrival.
- [x] Connect travel tasks to live observations and authorized actions, then independently verify arrival.

- [x] Start the configured server on authorized join requests, prevent duplicate instances and verify readiness before connecting.
- [x] Verify on-demand startup, unchanged PID on repeated readiness checks and clean manual stop on Mint.

## Resource gathering experiments

- [x] Verify read-only resource scouting on Mint and compare position and inventory after reconnecting.
- [x] Verify the stopped experiment_002 baseline against an isolated restore.
- [x] Simulate a single red sand harvest and reconnect to verify the result.
- [x] Define and test one explicitly requested harvest with live target checks and inventory verification.

## Inventory and prerequisites

- [x] Test crafting table prerequisite generation with empty and partially stocked inventories.
- [x] Verify inventory capture and offline crafting table planning on Mint.
- [x] Verify the read-only crafting table supply check on Mint against a fresh inventory and local scan.
- [ ] Verify resource availability before executing a generated prerequisite.

- [x] Verify bounded log exploration on Mint and confirm the final position and inventory after reconnecting.

- [x] Verify independent return to the starting block from two locations.
- [x] Verify resource-directed navigation using live canopy clues.
- [x] Compare the forward view with the local square and verify position and inventory after manual respawn.

- [x] Verify offline log recall and live re-identification from the remembered viewing block on Mint.

- [x] Verify approach log with an elevation change, independent position and sight confirmation, and no harvest on Mint.

- [x] Verify one adjacent oak log harvest, pickup after reconnect and updated crafting prerequisites on Mint.

## Gathering and tool selection

- [x] Parse one gather <resource> <quantity> command and generate the plan from version-specific knowledge, current inventory and world observations. Keep resource-specific checks in reusable rules.
- [x] Verify automatic pickup from a one-block cut and return to the starting block on Mint.
- [x] Verify a ground cut, retained footing, visible depression and inventory after reconnect.
- [x] Verify gather sand 1 on ordinary sand, keeping red sand distinct. Test unsupported requests, quantity limits and interrupted collection without duplicate digs.
- [x] Verify craft crafting_table 1 from a live oak search through confirmed inventory. Part of the stone pickaxe order from an empty inventory (2026-12-24).
- [x] Verify the first table from four existing oak planks and a repeat with the table held.
- [x] Verify craft crafting_table 2 with one table and one oak log, then repeat without consuming more supplies.
- [x] Craft four oak planks and a crafting table from the verified log. Confirm each inventory change before continuing.
- [ ] Compare hand gathering, equipping a suitable tool and crafting one. Account for valid drops, durability, travel, crafting time and the remaining workload.
- [ ] Test first-log gathering by hand, a wooden pickaxe for stone when needed, and a stone axe for a larger wood order. Reuse available tools and recalculate after inventory changes.
- [ ] Pick up logs and other drops he missed before leaving. One was left behind live on 2026-12-24.

## First playable milestone

- [x] Connect Adam and the owner to the same unmodified test world.
- [x] Build “Adam, come here” and “Adam, stop” with phrases and replies in JSON. Hills, ponds, dead ends, strangers, cancellation and 60 random worlds pass in simulation (`scripts/check_live.py`).
- [x] Walk to the owner and stop on request, live on orders typed in the terminal (2026-12-24, `experiment_003`). His chat replies were accepted by the server.
- [x] Accept “Adam, come here” and “Adam, stop” from the owner in the game chat. Test a blocked route live. No teleporting or operator privileges.
- [x] Walk smoothly across open, level ground. Settle at each block near drops, fluids and height changes. Shown with simulated physics.
- [x] Verify the faster walking live. Straight stretches went from 1.2 to 2.5 blocks a second (2026-12-25).
- [x] Take “make” orders in chat and keep listening while working. Stop, come and small talk at 30 different moments pass in simulation.
- [x] Verify smooth walking and “make” orders live, with a stop during work and a later order that reuses the materials (2026-12-24, typed in the terminal).
- [x] Record arrival, failure or cancellation before adding more agents.

## Presence and home bases

- [x] Set home, go home, and take gathering orders in chat that end in a chest at home. Shown in simulation (2026-12-24).
- [x] Verify setting home, gathering two logs, storing them in the home chest, and going home live (2026-12-24, orders typed in the terminal).
- [x] Verify gathering sand live. He brought one home on 2026-12-25 (`experiment_003`).
- [x] Work on the wheat and sugar cane farms: cut what is ripe, plant again, bring the harvest home. Shown in simulation and on a copy of the real island (2026-12-25).
- [x] Verify the wheat and sugar cane farms live. He cut and planted wheat, cut sugar cane and stored both at home (2026-12-25, `experiment_003`).
- [x] Walk on any whole block that does no harm, and at full pace beside farmland. Shown in simulation (2026-12-25).
- [x] Verify the quicker farm walking live. 778 stretches on 2026-12-25 and 26, of which 6 were refused (`experiment_003`).
- [x] Make bread and most other things the game has a recipe for, harvesting what is missing. Shown in simulation (2026-12-25).
- [x] Harvest pumpkins and melons and plant their seeds. Shown in simulation (2026-12-25).
- [x] Understand orders in everyday words, several in one line, and queue an order given during work. Shown in simulation (2026-12-25).
- [x] Make bread live, on request and by himself (2026-12-25, `experiment_003`).
- [x] Two orders in one line live: "farm and make bread" (2026-12-25, `experiment_003`).
- [x] Verify harvesting pumpkins live: 12, 11 and 11 cut (2026-12-25, `experiment_003`).
- [x] Take orders for more than four of an item, such as ten bread, and bring more than four at a time. Up to 16. Shown in simulation (2026-12-26).
- [x] Let Hermione keep the recipes the server announces and answer questions about them, and Caesar plan with them. Checked against all 1,290 recipes of the game and with made-up ones in simulation (2026-12-25). Live the list was unreadable at first, because the packet library numbers the kinds of recipes wrongly. Corrected in memory. After that the long report was cut off at 64 KB and ended every session, until the adapter wrote it in pieces.
- [x] Look for wheat seeds in the grass, on request, for a bare field or when few are left. Shown in simulation (2026-12-25).
- [x] Verify the recipe book live: 966 recipes read, a repeater explained, a copper ingot smelted (2026-12-25, `experiment_003`).
- [x] Gather sand when a goal needs it, such as glass. Shown in simulation (2026-12-26).
- [x] Plant trees near home, on request or by himself when there are saplings. Shown in simulation (2026-12-25).
- [x] Plant a tree farm live: 12 saplings (2026-12-25, `experiment_003`).
- [x] Verify live that he later cuts the trees he planted (2026-12-26, `experiment_003`).
- [x] Collect saplings on purpose by cutting leaves. Dropped: harvesting the tree farm gives back about as many as it uses.
- [x] Take shelter from thunderstorms, sleep in his bed, stop running from phantoms and stop freezing beside creepers. Shown in simulation (2026-12-25).
- [x] Take shelter from a storm live (2026-12-25). Sleeping failed there and was fixed and shown on a private real server: alone, with a second player, and refused near a zombie.
- [x] Verify sleeping live: he slept through a storm with the owner and packed his bed (2026-12-25, `experiment_003`).
- [x] Look after the farms without being asked. Shown in simulation (2026-12-25).
- [x] Walk over logs set in the ground, such as the frame of the wheat field, where he was stuck live. Grow carrots and potatoes. Shown in simulation (2026-12-25).
- [x] Find useful work without orders: farm, put things away, replace a tool, refill wood and coal. Shown in simulation (2026-12-25).
- [x] Verify live: work he chooses himself, and that an order ends it. He farmed on his own and turned to the beets when told (2026-12-26, `experiment_003`).
- [x] Make a hoe and bake bread from the wheat. Both shown live (bread 2026-12-25, hoe 2026-12-26). Extending a field is checked with the beetroot.
- [x] Make and place a chest when home has none or it is full. Shown in simulation (2026-12-26).
- [x] Take materials from the home chest for “make” orders.
- [x] Search in a widening pattern around home when nothing is in sight. Shown in simulation (2026-12-24).
- [x] Plan “make a bed” with Caesar, check the chests with Hermione, and send Adam to search and hunt. Shown in simulation (2026-12-24).
- [x] Verify making a bed, the search pattern and hunting live. A white bed was made on 2026-12-25.
- [x] Let headless explorers choose the search triangles, starting close to home and skipping known ground. Shown in simulation (2026-12-24).
- [x] Take on a lone ordinary mob when healthy and armed. Shown in simulation (2026-12-24).
- [x] Verify a fight with a lone zombie live. Won in seven seconds with the iron sword (2026-12-25, `experiment_003`).
- [x] Use a cold furnace that holds only fuel, and look in the chests when the owner says something is there. Shown in simulation (2026-12-24).
- [x] Let the explorers chart the island, then swim out over open water, land elsewhere and come back. Shown in simulation (2026-12-24).
- [x] Make the planner and the safety check agree about slopes under trees, cross ice, keep away from waterfalls and pits, and find the way home by the map. Shown on a copy of the real island (2026-12-24): no refused steps at the places where he got stuck live.
- [x] Chart one side only, such as “explore east”. Shown in simulation (2026-12-25).
- [x] Walk over farmland and paths, and swim to an owner across or out on the water. Shown in simulation and on a copy of the real island (2026-12-25).
- [x] Swim out on request (“explore the sea”) and get off ledges at the water. A first swim of 8 blocks to an islet worked live on 2026-12-25.
- [x] Verify live: a swim to other land and back. He swam to islets east of home and back to the mainland on 2026-12-25, with a detour that is now fixed.
- [x] Verify live: the furnace and the chest hint. Told of raw copper in the chest, he looked and smelted it (2026-12-25, `experiment_003`).
- [x] Let Caesar plan every “make” order, iron tools included, with ore search and smelting. Shown in simulation (2026-12-24).
- [x] Plan routes on a map of the seen chunks, kept between sessions. Shown on a private copy of the real terrain around home.
- [x] Learn from plants, water, drops and leaves, and keep the lessons.
- [x] Say where he is when stuck. Remember open orders and hand them out again when he is idle.
- [x] Verify the atlas, swimming, task memory and an iron sword live (2026-12-24 and 2026-12-25).
- [x] Remember where animals were seen across sessions, with the time of the sighting.
- [x] Make a better weapon before hunting when he carries the materials. Get sheep down from trees, and visit up to eight places where he has seen one before searching. Shown in simulation (2026-12-24).
- [x] Test a headless planner requesting a survey through an available agent, then releasing the assignment without losing either identity. The explorers sent Adam charting, and Caesar kept, resumed and closed his orders, live (2026-12-25).
- [x] Cook raw meat from the chest without being asked. Shown in simulation (2026-12-26).
- [x] Verify live: ten bread, two glass with sand he fetched, and one tree when asked (2026-12-26, `experiment_003`).
- [x] Verify live: another chest when the others are full, and meat cooked without being asked (2026-12-26, `experiment_003`).
- [x] Bring home what he made on request: “deposit glass”, and “drop off your stuff” takes it along too. Shown in simulation with an iron sword.
- [ ] Hand over what he made. He keeps it on him: two glass, live on 2026-12-26.
- [x] Look for what should be JSON in the code: 71 reasons, 26 numbers and three lists of blocks (decisions 424 and 425). Shown in simulation.
- [ ] More of it: how the order of work on the fields is chosen (`farm.py`), what counts as a cave (`mine.py`), and the nouns in sentences.
- [ ] Settle in at home: a fixed place for the bed, a permanent table and furnace, shelter there when it is close, light around it, and no dropped items lying about.

## Asked for by the owner

Asked for by the owner on 2026-12-31: that they do things on their own and not only what they are told.

- [x] Goals of their own: iron armor and a sword, chests in place of those lost, land not seen yet (decisions 377 and 378). Shown in simulation (2026-12-31).
- [x] Diamond gear to suit what each of them does (decisions 385 and 386). Shown in simulation.
- [x] Verify live: Eve makes a diamond sword. She chose it by herself, took 2 of 35 diamonds and had it 16 seconds later (2026-12-31, `experiment_003`).
- [x] Verify live: Adam makes a diamond pickaxe and then the rest. Pickaxe, sword, leggings, helmet and boots between 10:18 and 10:30 (2026-12-31, `experiment_003`). The chestplate waits until a quarter of our diamonds is enough.
- [x] Take the diamond pickaxe to the mine and use it for everything (decision 430, asked for on 2027-01-01). Shown in simulation.
- [ ] Verify live: Adam mines with the diamond pickaxe.
- [ ] Mend the diamond pickaxe once it is down to 100 uses, or make another. So far it only stays at home then.
- [x] Keep a diamond sword and fight with it. It was missing among the known weapons, so Eve put hers in the chest after a trip to the mine (2026-12-31, `experiment_003`).
- [ ] Verify live: Eve takes her diamond sword out again and fights with it.
- [x] Verify live: diamond armor takes the place of iron. Adam put his iron boots and helmet in the chest 15 minutes after he had made the diamond ones (2026-12-31, `experiment_003`).
- [x] Keep working on their own until told to stop (decision 389), count replaced chests rightly (391), drop a goal without prospects at once (392). Shown in simulation (2026-12-31).
- [ ] Verify live: the four fixes of 2026-12-31 (decisions 389 to 392). On the version before them Adam went idle after 6 minutes, and Eve put up two more chests that were not counted.
- [x] Know the land he stands on beside a gully. On 2026-12-31 Adam stood on a slope at (-121, 103, -1039) and took the nearest point of the map, at the bottom of a gully, for his place. So he believed he was on an island of 4 by 4 blocks and could not come home. Now a point at his own height goes first. On a copy of his map he is joined with home again.
- [ ] Verify live: Adam walks home from there.
- [ ] The closet (owner, 2026-12-31, decision 393). The room stands on the water north of home, 11 by 11 inside (x -74 to -64, z -750 to -740) and 4 high, floor at 62. The door is in the south wall at (-69, 63, -739), the sign `closet` above it at (-69, 65, -738). It lies about 39 blocks from the home spot, beyond the 16 blocks that count as home, so it has to be a second place for chests. In steps:
  - [x] Know the room: a sign `Closet`, or "this is the closet".
  - [x] Hermione measures the walls and plans which chest goes where, from what lies in the chests outside, and tells the owner before anything is moved.
  - [x] Put up the chests with their signs, group by group. Done live (2026-12-31). Settle the order with the owner. Proposed from the door: tools and weapons, ores and ingots, stones, wood, food and crops, seeds and plants, everything else.
  - [x] Move the things in, one group at a time, and pick up the empty chests outside. Private chests stay as they are. Done live (2026-12-31).
  - [x] Later chests go on top of their own group in the closet, not anywhere at home (decision 407). Shown in simulation, not live yet.
- [x] Name the work they chose themselves when asked what they are doing (decision 380). Adam said there was nothing left to do while he was at the tree farm (2026-12-31, `experiment_003`). Shown in simulation.
- [x] Say where they are when they sign out badly hurt (decision 381). Shown in simulation (2026-12-31).
- [x] Verify live: each chooses a goal, works on it between other jobs, and says when it is reached. Eve reached the first one (2026-12-31, `experiment_003`).
- [ ] Characters, so that they choose differently in the same situation. So far only the order of their goals differs.
- [ ] Learn from results: more of what pays off, less of what fails or hurts.
- [ ] Compare the other models on this machine with the rules. The best one may choose between goals if it does better.
- [ ] More goals, such as a lit home, a bigger chest room, or finishing a cave.

- [ ] Watch the owner when there is nothing to do, and learn. First step: note what the owner plants, breaks and builds, and where, and tell on request. Second: look after what was planted. Third: offer to repeat it.
- [ ] Say whether something can be tamed, and answer other general questions about the game.
- [ ] Find anything that is not near home, bring it back and plant it if it grows.
- [x] Harvest the tree farm: cut the grown trees, plant again and bring the wood home. Shown in simulation, the felling also on a private real server (2026-12-26).
- [x] Verify cutting and replanting the tree farm live. He went on after sleeping through a storm (2026-12-26, `experiment_003`).
- [x] Verify live that the wood comes home and that new trees are counted: 89 logs, and both saplings planted since the fix counted (2026-12-26, `experiment_003`).
- [x] Harvest the tree farm when the wood in the chest runs low. “Harvest a tree” cuts one tree, not all of them. Shown in simulation (2026-12-26).
- [x] Suggest planting trees only when there may be room. Shown in simulation (2026-12-26).
- [x] Stop going out for coal again and again when none is found nearby. After each trip without any he waits twice as long, up to a day. Shown in simulation (2026-12-26).
- [x] Beetroot, first part: know it as a crop and take its seeds from the chest. Shown in simulation (2026-12-25).
- [x] Beetroot, second part: make a new plot like the wheat field and plant it there. Shown in simulation, the groundwork also on a private real server (2026-12-25).
- [x] Verify laying out and planting the beetroot field live (2026-12-26, `experiment_003`).
- [x] Verify live that the beetroot field grows with the harvest: from 3 plants to 75 in a day (2026-12-26, `experiment_003`).
- [x] Give a field one crop. No wheat goes into the beetroot plot, also when a place in it is bare. Shown in simulation (2026-12-25).
- [x] Let Hermione remember places the owner names, tell where they are and forget them. Shown in simulation (2026-12-25).
- [x] Verify the place notes live (2026-12-26, `experiment_003`).
- [ ] Walk to a named place on request, and keep away from marked dangers. The first one is the spider spawner at -73 36 -650.
- [x] Understand small misspellings of items, such as “beat seeds”. They are words in `policy.json` (2026-12-31). Of 146 different lines the owner has said in the game, 8 are still not understood.
- [x] Count beetroot seeds when asked “how many beet seeds do we have”. The answer names beetroot, because words for seeds other than wheat cannot be set in JSON yet. Done the night of 2026-12-31.
- [x] Understand “deposit iron sword” (decision 417) and “mine” alone.
- [ ] Answer questions about animals that give us nothing, such as “have you seen a fox?”. The map does not keep those yet.
- [x] Understand “plant spruce”: plant one kind of tree (decision 419). Shown in simulation.
- [x] Go to sleep when told. Shown in simulation (2026-12-25).

- [x] Make sure the farm round takes care of the beets. On his own rounds he cut 24 and later 74, and planted them again (2026-12-26, `experiment_003`). The round makes the field bigger only with four spare seeds, an order with one.
- [x] Count a farm round that brought something in as done, also when he runs out of actions before the field is finished. On 2026-12-26 he said “No wheat so far” with 140 wheat in his bag, and the round counted as failed, so the next one waits six hours instead of coming at its usual time.
- [x] Look after every field. Rounds always began with the beets and the wheat and ran out of actions, so sugar cane and pumpkins were left out from 2026-12-27 on. A round now begins with what has waited longest. Shown in simulation (2026-12-28).
- [x] Seen live: Eve cut 38 sugar cane and 34 pumpkins before the beets (2026-12-28).
- [x] When a farm block has been trampled to dirt, hoe it again and plant it (owner, 2026-12-28). Seen live on 2026-12-29: Eve hoed four of five in the beet field and planted them.
- [x] Look for trampled ground again from inside the field. Shown in simulation (2026-12-29). Verify live: (-84, 64, -709).
- [x] Pick up all of the harvest (owner, 2026-12-29). Shown in simulation (2026-12-29). Verify live.
- [x] Add a third chest when two double chests are full. He tries every chest once, a double one as one chest, and then makes another. Done live (2026-12-26, `experiment_003`).
- [x] Open chests and put things away with a full bag, and empty it before a job. Shown in simulation (2026-12-26). After a creeper blew up a chest his bag was full, and he could open none.
- [x] Forget a chest that is gone, with what was in it, and go on with the others. Shown in simulation (2026-12-26).
- [x] Step down from a chest, also to get away from a mob. Shown in simulation (2026-12-26). On top of one he could not move for 15 minutes, until a creeper came.
- [x] Verify live: he empties his bag into the moved chests and goes mining (2026-12-26, `experiment_003`).
- [x] Ask before using up scarce material for a tool. Shown in simulation (2026-12-27).
- [ ] Extend the sharing rule, a quarter and a stack at most, to everything else he takes by himself, such as torches. Settle first what counts as borrowed and comes back.

## Chests

Asked for by the owner on 2026-12-28, to be done right after mining. In this order:

- [x] Find every chest. Shown in tests (2026-12-28). A look reports up to 64 chest blocks, 16 blocks round the home spot count as home, and after the last known chest he looks round once more. Why some were missed:
  - One look reports 16 chest blocks at most, and at home that limit is reached.
  - At home only chests within 8 blocks of the home spot count. The one at (−85, 64, −712) and (−85, 64, −713) is seen on every look and was never opened.
  - A chest is only noticed from a place where he can see it.
- [x] Verify live: the one at (−85, 64, −712) and (−85, 64, −713) was opened, and all eleven known at home (2026-12-28, `experiment_003`).
- [ ] Walk round at home until every chest has been seen, if some are still missed.
- [ ] Give every chest a place it belongs to: home, mine, outpost or scattered. Keep that between sessions, show it on request, and let the owner correct it.
- [ ] Count what is in each: Hermione opens all of them, and says on request where they are, what each holds and how full it is.
- [x] Make double chests: a new one goes beside a single one and is placed from its front, so that the two join. Shown in simulation (2026-12-28).
- [ ] Verify live: the next chest they add at home joins a single one.
- [ ] Join the single ones that stand there already. They have to be emptied, taken up and placed again. They put single ones beside each other: four stand in a row from (−83, 64, −703) to (−83, 64, −706). They face the wrong way, so they do not join (confirmed by the owner). Emptying and taking up chests that hold things needs care, so ask the owner first.
- [x] Rule 1: press into blocks all there is a stack or more of. Nothing is kept loose (owner, 2026-12-28). Blocks count as what is in them, and he opens them when loose ones run out. Hermione gives the order. Shown in simulation (2026-12-28).
- [x] Smelt raw metal at home in up to four furnaces while he does other work, with a stack of ingots kept loose (decisions 369 to 372). Shown in simulation (2026-12-30).
- [x] Get up again after dying in an earlier session, and stay in the shelter while a creeper is outside (decisions 374 and 375). Adam opened his shelter beside a creeper and died, and could not sign in again (2026-12-30, `experiment_003`). Shown in simulation.
- [x] Take a sword along, not only a pickaxe (decision 376). Adam went into the caves without one (2026-12-30, `experiment_003`). Shown in simulation.
- [x] Run on when hit from behind (decision 382), and do not go back by themselves after nearly dying (decision 383). Leaving a cave on 2026-12-31 Eve stopped at every blow, came 7 blocks far in about 12 seconds, signed out nearly dead and later went straight back (`experiment_003`). Shown in simulation (2026-12-31).
- [ ] Verify live: running from a monster in a cave.
- [x] Clear wheat out of the beet field (owner, 2026-12-31). About 14 wheat stood along the south edge of the beets, and Eve cut and planted it again each round (decision 384). Shown in simulation.
- [ ] Verify live: beets stand there after the wheat is ripe and cut once more.
- [ ] Find out why he left the lapis at (-55, 20, -637), which he stood next to (2026-12-30, `experiment_003`).
- [x] A long walk home and getting ready use up the actions of a cave trip, so that hardly any are left for the cave itself. The digging now has actions of its own (decision 414). Adam made such a trip to the mine in 30 seconds on 2026-12-31, for nothing. Shown in simulation.
- [ ] Do not lead a creeper past the chests. On 2026-12-30 it chased Eve through them, and the iron and copper chest and four others blew up.
- [x] Tell the owner when a chest at home is gone, and what was in it. Said by whoever goes there and finds it gone (decision 421). Shown in simulation.
- [x] Verify live: smelting at home. Eve filled a furnace with 23 raw copper by herself and came back for the ingots 25 minutes later (2026-12-30, `experiment_003`).
- [ ] Verify live: they make more furnaces near the chests, and one stays free for cooking.
- [x] Put ore, ingots and diamonds away before a trip to the mine (decision 373), say what he left smelting below, and say "I don't know this part of the mine" when he is lost down there. The first shown in simulation (2026-12-30).
- [ ] Have raw food cooked the same way, without waiting beside the furnace.
- [x] Put things into chests with room first. They tried the nearest ones first, though these were full, and came last to the almost empty one at (-85, 64, -712). Shown in simulation (2026-12-28).
- [x] Seen live: 102 hay, 70 copper, 57 raw copper and 21 lapis blocks in one round (2026-12-28).
- [x] Go back to the table when the last chest is out of its reach. He wanted a new table beside the stairs and gave up on the iron. Shown in simulation (2026-12-28).
- [x] Seen live: Eve pressed 15 iron and 8 hay blocks (2026-12-28).
- [x] Seen live: he pressed 66 blocks of all six kinds in two rounds, and none was refused for want of a table (2026-12-28).
- [x] Notice what a chest took when it could not take all, and how many slots are free. Seven loads were counted only at the next look (live, 2026-12-28). Shown in unit tests.
- [x] Rule 2: what fills 16 stacks or more gets a chest of its own (decision 316). Hermione orders it, or the owner says “sort the chests”. Shown with the real chests on a copy of the real home (2026-12-28).
- [x] Seen live: all 6080 cobblestone moved into two double chests of its own (2026-12-28).
- [x] Find room for the next chest (decision 320). For the wheat seeds Adam gave up with "No level place for a chest here", three times (live, 2026-12-28). On a copy of home as it was then, one round now gathers all 6491 wheat seeds and 1654 beetroot seeds.
- [ ] Verify live: wheat seeds and beetroot seeds each get their chests, and new ones go there.
- [x] Get off a pumpkin between its stems (decision 321). Eve stood stuck on one at (-96, 65, -693) on 2026-12-28. Shown on a copy of the real patch.
- [ ] What grows gets a chest at its field from two stacks on, not only from 16.
  - Agreed on 2026-12-28: first cobblestone (95 stacks) by the mine entrance at (-74, 62, -693), then wheat seeds (90) and beetroot seeds (24) at the edge of their fields, never on farmland or in a walkway. Double chests, with another beside one that is full.
  - Hermione chooses the thing and the place. One agent at a time gathers it out of the mixed chests. Seeds left over are stored, not composted.
- [x] Rule 3: like things together, such as logs, planks and sticks. The owner marks a chest for a group with a sign, such as `logs`, `food` or `blocks` (decision 322). Shown in simulation.
- [x] Rule 4: one chest only for what is not sorted. The owner marks it with the sign `unsorted` (decision 318).
- [ ] Hermione tells Adam or Eve to do all this, and says on request where things are. The rules are the owner's, from 2026-12-28. Nothing is thrown away.
- [ ] Make the home base bigger. What counts as home went from 8 to 16 blocks round the home spot on 2026-12-28 (`home.radius`), which also holds for the furnace and the table. Still to do: more room to build in, and a place for each kind of thing.
- [x] Give home satellites, first part (owner, 2026-12-29): tree farm and farms for one crop, several or all, named by a sign or by telling Hermione. Shown in simulation (2026-12-29). Verify live.
- [x] Read the signs live: tree farm at (-57, 64, -723) and the beetroot seeds chest (2026-12-29).
- [x] Go on when the server does not answer about the bag, instead of ending the session (Adam, storm of 2026-12-29). Verify live.
- [x] Cut what is grown at the tree farm, wild trees as well, and plant again; Caesar has it in his rotation (owner, 2026-12-29). Seen live: Adam cut 12 and planted 10. 20 minutes later Caesar proposed it, and he cut 8 and planted 8.
- [x] Take an axe to the trees (owner, 2026-12-29). Shown in simulation. Verify live.
- [x] Take shelter beside a furnace or a chest (decision 364). In the storm of 2026-12-30 Adam opened the furnace instead, could take nothing in hand any more, and his session ended. Shown in simulation. Verify live.
- [x] Walk to open ground when there is no place for a shelter (Eve in the pumpkin patch, 2026-12-29). Shown in simulation. Verify live.
- [x] Harvest the whole pumpkin patch and mend what was trampled there (owner, 2026-12-29). Shown on a copy of the world: 18 of 18 cut, 13 planted. Seen live: Eve cut 57 and hoed 15 (2026-12-29).
- [ ] Find out why Adam twice stood still for eight seconds after coming down a slope (`glide` stalled, 2026-12-29, 20:19 and 20:20 UTC). Not seen in simulation.
- [ ] Cut the last log of trees taller than seven. One of them is left hanging now.
- [ ] Satellites, second part: what the home entrance and the mine entrance are used for, and small chests at a satellite, which shortens the walks.
- [x] Signs at chests (decisions 318, 319): an item name, `private` or `unsorted`. Asked for by the owner on 2026-12-28. Shown in simulation, and the reading of signs on a private vanilla server (2026-12-28).
- [ ] Verify live: a private chest stays shut, a chest with an item name gets only that, and `unsorted` takes the rest.
- [x] Put up signs at the chests they make themselves (decision 331). Shown in simulation, and the hanging of signs on a private vanilla server (2026-12-29).
- [x] Another chest with the same sign when those with it are full (decision 332). Shown in simulation (2026-12-29).
- [x] Keep room for loose things when empty chests are picked up. On 2026-12-29 none was left, because the 19 chests took the last slot.
- [ ] Verify live: a sign on the beetroot chest, and another chest when one with a sign is full.
- [ ] Find out why Eve's walks stalled for a moment at the step at (-85, 65, -702) and (-92, 65, -695) (2026-12-29).
- [x] Seen live on 2026-12-29: 19 empty chests picked up, the third `Wheat seeds` chest in use, and 39 iron ingots fetched from the mining room.
- [x] Understand signs for a group, such as `logs` or `planks`, and several things on one sign (decisions 322, 323).
- [x] Use an empty chest before making one, and do not go out for wood when a chest is gone (decision 324). Seen on 2026-12-29.
- [x] Adam ended with "maximum recursion depth exceeded" on 2026-12-29: with a few loose coal and coal blocks in the chests he planned to open blocks for ever.
- [x] Eve was stuck inside a pumpkin that had grown where Eve stood (2026-12-29, 13:25 UTC). It is picked now. Shown on a copy of the world.
- [x] Reach chests in a pile, up to the fifth (decision 325). The third `Wheat seeds` chest was out of reach on 2026-12-29. Shown in simulation.
- [x] Fetch what was mined from the mining room when asked (decision 329). Shown in simulation (2026-12-29).
- [x] Move loose things into the `unsorted` chest and pick up empty chests without a sign (decisions 327, 328). Shown in simulation (2026-12-29).
- [x] Adam signed out on 2026-12-29 (14:15:30 UTC) in the middle of an order. The journal had grown to 95 MB and was read from the start each time, until the adapter gave up on the planner after 10 seconds (decision 330). Shown in tests, and measured on the real journal.
- [ ] A chest room: chests higher than five need a floor or steps to stand on.
- [ ] Verify live: `seeds`, `wheat and hay and bread`, the unsorted chest is emptied, "sort cobblestone", and a trip to the mine with coal blocks in the chests.

- [x] Adam signed out by himself at 17:55:46 on 2026-12-28, on the way to the mine. A likely reason was found on 2026-12-29: when something blocked his way in the mine, writing the log failed and ended the session.

## Mining

- [x] Mine gold, redstone and diamond, which need an iron pickaxe: take it from the chest or make it when he knows of such ore, keep it for that, and go back. Shown in simulation (2026-12-26).
- [x] Verify live: gold at (−96, −4, −623). He took the iron pickaxe from the chest and dug six (2026-12-27, `experiment_003`). The redstone at (−43, 13, −640) is already gone.
- [x] Look again at ore he has given up, on up to three trips. Shown in simulation (2026-12-26).
- [x] Verify live: the four iron ore near (−114, 9, −638). They were behind a hole whose floor he would not dig (2026-12-27, `experiment_003`).
- [x] Mine for ore that does not show at the surface (2026-12-26, `experiment_003`).

Phase 1, work in the owner's mine. It is a lit staircase one block wide from about (−74, 62, −690) south to y −4, dug by the owner. The agent learns where it is from the owner, not from this file.

- [x] Let the owner name the mine: “Adam, this is the mine”.
- [x] Walk down and back up the owner's stairs, also without daylight, and keep to them past the spawner at about y 36.
- [x] Take ore that shows beside the stairs first, then dig straight side tunnels, with torches. Do not damage the stairs.
- [x] Turn back for lava, water, open caves, mobs, hunger, low health or a worn pickaxe. Go on at the same place next time.
- [x] Keep cobblestone until the bag is full, then drop it to make room for something better.
- [x] Take turns between farming, mining and other own work, instead of always doing the first in the list.

The owner called phase 1 done on 2026-12-26 after two live trips with 56 and 48 raw copper. Not seen live: turning back for water, caves and mobs, dropping cobblestone, and taking turns over a longer time. These are shown in simulation. On the second trip he stopped putting up torches, because those of a tunnel behind the rock counted as light. Fixed since.

- [x] Take iron and coal for a “make” or “get” order from the mine first, also from new tunnels. Shown in simulation on 2026-12-26.
- [ ] Verify live: getting free when gravel falls on him. Shown on a private vanilla server on 2026-12-26. Digging through gravel is done live (2026-12-26).
- [x] Run from a creeper above ground without stopping on every step. In the same 160 random monster worlds 1 ends in his death, before it was 4 (simulated, 2026-12-26).
- [x] Walk the stairs faster. On a private vanilla server 16 steps take 8 to 9 seconds instead of 20 to 25 (2026-12-26). The same goes for hills.
- [x] Verify live: stairs in one go, 16 steps in 8 seconds (2026-12-27, `experiment_003`).
- [x] Verify live: hills in one go. 76 of 86 runs over three blocks or more of height worked, up to eight (2026-12-27 and 2026-12-28, `experiment_003`).
- [x] Take ore out of the floor and close the hole. Nine coal ore lay in his tunnel floors, and he came home without coal (2026-12-27). Shown in simulation and on a private vanilla server (2026-12-27).
- [x] Verify live: copper out of floors and steps, nine of them, each hole closed (2026-12-27, `experiment_003`).
- [x] Do not pace between two places for ore that shows only from one of them. He did so for more than a minute at (−82, 52, −672) on 2026-12-27.
- [x] Verify live: fewer stairs. Before, he climbed up to 279 blocks on a trip. On 14 trips on 2026-12-27 and 2026-12-28 it was mostly 86 to 128, up and down together, and 220 at most.
- [x] Verify live: coal out of the floor, near (−66, 51, −665), with the seam behind it: 43 pieces (2026-12-27, `experiment_003`).
- [x] Verify live: “go coal mining” (2026-12-27, `experiment_003`), with 44 coal.
- [x] Verify live: coal comes home from the mining room: 25 pieces (2026-12-27, `experiment_003`).
- [x] Use stone and iron pickaxes until they break, the most worn first, and take them from home in one go.
- [x] Verify live: the worn stone pickaxes at home get used up and no longer pile up. Several trips on 2026-12-27 (`experiment_003`). The last one broke two without stopping a dig.
- [ ] Put a worn diamond or enchanted pickaxe in the chest at home. So far he only stops using it. He has none yet.
- [ ] Gathering that decides more by itself and follows fewer fixed steps. The owner's focus for the branch `legion`.
- [ ] Go on mining through the night and storms until the owner calls him, instead of waiting below the entrance. “Go to sleep” must work down there too.
- [ ] With building: a fixed bed at home for his respawn point, as part of a home circuit, and perhaps one in the mining room. He picks up his bed after sleeping.
- [x] Dig across the tunnels first, and hang torches by the light level. The level he works out was the server's own at seven distances from a torch, on a private vanilla server (2026-12-27).
- [x] Verify live: tunnels across, and torches by light level. Every night trip of 2026-12-27, with about 90 torches (`experiment_003`).
- [x] Bring gold home: six gold ingots (2026-12-27, `experiment_003`).

- [x] Verify live: a diamond he had to leave. He took the iron pickaxe from the chest and went straight to it, at (−86, 9, −660) (2026-12-28, `experiment_003`). Eight diamonds lie in the mining room.
- [x] Dig side tunnels off a tunnel that ended at water or a cave (decision 305). Live on 2026-12-28 at height 44, where 18 were possible.
- [x] Two agents in the mine at the same time (decisions 303 and 304). Live on 2026-12-28: Adam at height 44 for coal, Eve at 20 and 8 for iron. Both used the room, and the map kept what either dug.
- [x] Verify live: they pass each other on the stairs. Adam going up and Eve going down, one block apart at y 41, without getting stuck (2026-12-28, `experiment_003`).
- [x] Make room for more tunnels. On 2026-12-28 every tunnel between y 8 and y 52 was finished or blocked, and trips came home with nothing. Tunnels off the stairs may now be 96 blocks long instead of 48, and ores are looked for up to 20 blocks from their height instead of 12 (decision 309).
- [x] Verify live: trips bring ore again, from beyond the old ends at heights 16 and 52. Together 16 iron ingots and 8 coal by Adam, 2 iron ingots and 3 coal by Eve (2026-12-28, `experiment_003`).
- [x] Two in the mine should not go for the same ore. Both walked to the coal at (−17, 15, −654) and stood in the same place for a while (2026-12-28). Each reserves the ore he is going for (decision 422). Shown in a unit test.
- [x] Verify live with two in the mine. Adam at height -58 and Eve at 16, each after an ore of their own, both home unhurt (2027-01-01, `experiment_003`).
- [x] Find more places for coal: height 52 and longer side tunnels (decision 347). There is almost no coal at the surface.
- [x] Verify live: a coal trip brings more than the 4 pieces of 2026-12-29. Three trips for coal brought 0, 17 and 17, with 65 raw copper (2027-01-01, `experiment_003`).
- [ ] Do not dig north at height 52 again and again. Five tunnels ended at water there on two trips (2027-01-01).
- [x] Dig the stairs deeper, for diamonds and redstone (decision 348). On a copy of the world he dug all 42 steps down to height -52 in one trip.
- [x] Verify live: "dig the stairs deeper". Adam dug all 42 steps, down to height -52, in one trip (2026-12-29, `experiment_003`).
- [x] Verify live: a trip for diamonds from the new stairs. Four trips to height -58 brought 16, 3, 6 and 4 diamonds and 93 redstone (2027-01-01, `experiment_003`).
- [x] Dig a second level near height -58 (decision 409). On a copy of the world he dug down to it and 56 blocks east on one trip, unhurt, without finding a diamond yet (2026-12-31). The one at -52 is used up where he has dug: two trips on 2026-12-30 brought 2 flint and nothing. A comparison with a copy of the world showed that he left no ore he could see. Most diamonds and redstone are between -55 and -63. Small pools of lava lie between -54 and -57.
- [x] Verify live: a trip for diamonds to height -58. Adam dug there and brought home 1 diamond and 9 redstone (2026-12-31, 23:51).
- [ ] A second mining room near the bottom, when the way up and down takes too long.
- [x] Go spelunking, first part: explore, light, break through and take the ore (decisions 349 to 351). On a copy of the world he mapped 300 new places on one trip.
- [x] Verify live: "go spelunking" opens caverns. Eve broke through to the abandoned mine from four tunnels at height 44 (2026-12-29, `experiment_003`).
- [ ] Verify live: "go spelunking", with monsters about.
- [x] Be ready for cave spiders in the abandoned mine (decisions 352 and 353). Two of their spawners are near: (-92, 45, -743) and (-133, 34, -712).
- [ ] Verify live: a cave spider, and staying away from their spawners.
- [x] Do not end a trip to the caverns at the first creeper or skeleton (decisions 354 and 355). Eve did twice on 2026-12-29.
- [ ] Verify live: charging a skeleton, and going on after a creeper.
- [ ] Milk against poison, and cutting through cobwebs. So far webs are a wall to them.
- [x] Put the spider spawner at (-75, 36, -652) out of action. The owner lit it on 2026-12-30; a lit spawner counts as safe now (decision 362).
- [x] Verify live: exploring the large cave at (-61, 33, -670), past the lit spawner: 52 raw copper, 2 raw iron and about 270 new places in one trip, without a fight (2026-12-30, `experiment_003`). There is more to see there.
- [x] Turn back on the way out when a spawner turns out to be lit (decision 365). On 2026-12-30 he went home without seeing the cave. Shown in simulation. Verify live.
- [x] Keep ordinary mining out of natural caves (decision 356). Both went into the large cave at (-140, 5, -640) for ore on 2026-12-29 and 2026-12-30 and signed out badly hurt.
- [x] Stop getting stuck on steps that cannot be climbed and floors that are gone (decision 357). It explains all 67 such stops of 2026-12-29 and 2026-12-30.
- [x] Verify live: a full mining trip without going into a cave or getting stuck. Seven in one night, all brought home (2027-01-01, `experiment_003`).
- [x] Caves the owner's way (decisions 358 to 360): look first, stay out of a crowd, fight from the tunnel, close it, heal, light, then mine. Shown in simulation.
- [x] Verify live: "go spelunking" stays out of a cave with a creeper in it and closes the tunnel (2026-12-30, `experiment_003`).
- [x] Keep a tunnel closed for the whole trip, take cobbled deepslate when cobblestone is short, and do not plan a way to ore over a hole in the floor. All three went wrong on that trip.
- [ ] Verify live: a fight in a shallow cave, and closing the main stairs.
- [ ] Three cave spiders waiting right behind a corner. In simulation he had to sign out, badly hurt, in 3 of 20 such trips.
- [x] Verify live: he finds his way out after he was signed out in the middle of a dig (decision 367). Home from height -52 in 98 seconds (2026-12-30, `experiment_003`).
- [x] Understand "follow me" as "come here" (decision 411, asked on 2026-12-30).
- [x] Do not slow down beside water, at the farm and at corners, and do not duck in doors (decisions 426 to 428, asked for on 2027-01-01). On a copy of the land at home the way along the shore takes 2.6 seconds instead of 5.8.
- [ ] Verify live: walking along the water and through the door of the closet.
- [x] Verify live: "follow me" in the open. Adam came within sight of the owner, but not through the closet door (2027-01-01).
- [x] Follow the owner through the door of the closet, in and out (decision 440). Shown in simulation.
- [ ] Verify live: "follow me" into the closet and out again.
- [ ] The same for any other door. He must also find out again afterwards.
- [ ] Really follow the owner about until told to stop.
- [x] Verify live: the lower part of the big cave, from about (-49, 25, -676), with the limit of 40 blocks (decision 366). Two trips without a fight, 6 raw iron (2026-12-30, `experiment_003`).
- [ ] Note cave openings on the surface while exploring, and begin with those.
- [ ] Close small gaps in a tunnel floor, such as the one at (-94, 3, -631). About 20 tunnels lie beyond it.
- [x] Say "I'm out" and not "I couldn't get out of the mine" when he did get out (2026-12-30).
- [x] Understand "sort", "farm wood" and "make iron armor" (decision 361).
- [ ] Verify live: "make iron armor".
- [x] The report after a mining trip names wheat and seeds that did not come from the mine. They are left out now, shown in simulation.
- [ ] Go spelunking, what is left:
  - Remember drops, water and lava in each cavern, and which ways lead in and out.
  - Bridge or close small drops, and leave deep ones and lava alone.
  - Both together: one lights and digs while the other keeps watch.
- [ ] Verify live: one waits while the other uses the mining room. Shown in simulation (2026-12-28).
- [x] Find out whether height 44 is worth it for coal. It is not: mostly copper, and used up after four trips (2026-12-28).
- [x] Look for coal at another height (decision 347).
- [x] Go home before packing for the mine. Sent from about 290 blocks away, Eve gave up with “I can't get at the chest” (2026-12-28). Shown in simulation from about 40 blocks.
- [x] Verify live: the same from far away. Eve walked home, packed and went down (2026-12-28, `experiment_003`).
- [x] Only say “we're low on” something when it is. Caesar named whatever there is least of, also with about 150 coal in the chests (2026-12-28).
- [x] Bring home from the mining room whatever is of no use there (`mine.room.keeps` and the supplies stay). Shown in simulation (2026-12-28).
- [x] Verify live: the eight diamonds and all the lapis lazuli came home (2026-12-28, `experiment_003`).

Phase 2, a small room in the mine, so that he can stay down longer. Built on 2026-12-26 and shown in simulation, over four trips in a copy of the real world, and in parts on a private vanilla server: a double chest, the furnace burning while he is away, and crafting at night. The items stay open until they are seen live.

- [x] Dig the room beside the stairs and put a furnace, a crafting table and a double chest in it. Done live on 2026-12-26, in about two minutes. It is made on the first trip after the chests at home hold what it needs.
- [x] Stock it with a quarter of our logs, coal and charcoal, a stack of each at most, and top it up on every trip. Stocked live on 2026-12-26. Coal is topped up from home, 3 to 7 pieces a trip (2026-12-27).
- [x] Craft torches and pickaxes there before they run out, smelt ore while he digs, empty the bag into the chest, and bring the ingots home at the end of a trip. Done live (2026-12-26, `experiment_003`): 30 copper and 4 iron ingots on one trip.
- [x] Bring a stone shovel for dirt, gravel and clay. Iron pickaxes and better are kept for ore that nothing cheaper in the bag can break.

- [x] New ground for the mine: tunnels up to 48 blocks long, then branches off them. Done live on 2026-12-26; most of the coal came from the branches.
- [x] Verify live: iron ore at (−70, −3, −623), left behind earlier because he did not aim at its underside (2026-12-26, `experiment_003`).
- [x] Do not sign out while smelting four things or more. The session waited 40 seconds for an answer, and four pieces take a little longer. It ended Adam's session on 2026-12-28. Now the adapter's own limits always run out first.
- [x] Verify live: smelting four things or more in one go. 27, 30 and 8 raw copper, and all the ingots fetched later (2027-01-01, `experiment_003`).
- [ ] Verify live: charcoal at home. In the mining room he made 16 from 16 logs and burned some of it (2026-12-26).

- [x] Get out of a pit without help, by digging steps. Shown on a private vanilla server (2026-12-26).
- [x] Leave the hole he hid in by pillaring up instead of cutting stairs (owner, 2026-12-28). Done 2026-12-29 and tried on a private vanilla server, not yet seen in the live world.
- [ ] Find shelter in a storm when he cannot dig in. On the night of 2026-12-26 he stood outside near (−82, 63, −701) and tried again every minute, with phantoms after him.
- [ ] Verify live: getting out of a pit.

## Water and ways

- [ ] Walk on slabs and stairs.
- [ ] Harvest kelp. It grows under water, which no crop rule covers yet.
- [ ] Verify live: “come here” across the lake south of home. Farmland works since 2026-12-25.
- [ ] Consider boats for longer voyages. Their movement is not simulated yet. The owner has made one (2026-12-26). Later work.
- [ ] Better ways for long voyages, together with boats: plan the whole trip over the map first, by land and water, instead of leg by leg. Remember ways that worked and use them again. Later work.

## Bodies for the team

Asked for by the owner on 2026-12-28 (decisions 313-315). It comes after the dedicated chests, because the elf needs that sorting. In this order:

- [ ] Set up a second server folder with Fabric for 1.21.1 and a copy of `experiment_003`, beside the vanilla one. Only one of the two runs at a time, for want of memory.
- [ ] See Adam and Eve join it and work there as before, without changes on their side.
- [ ] Decide how agents without a paid account sign in on that server. It must stay closed to everybody else.
- [x] A call before everything an explorer says, in honor of “Hey! Listen!” (decision 395). Shown in simulation (2026-12-31).
- [ ] Skins for the explorers and the house elves. The owner is drafting them with ChatGPT (2026-12-31).
- [x] Personality files for SJ, SP, NT, NF and neutral, in `knowledge/personalities` (owner with ChatGPT, 2026-12-31). Nothing reads them yet. They must not override authorization or safety rules.
- [x] Caesar widens how far agents explore, tunnel and go into caves, step by step (decision 396). Exploring is shown in simulation, tunnels and caves are not yet.
- [x] Take over changed JSON files without a restart (decision 400). Seen live with both agents (2026-12-31).
- [x] Services that keep Adam and Eve in the world without a terminal (decision 399). Tested without a server, not live yet.
- [ ] Move more rules from code to JSON: what counts as a goal, and the words for seeds and other things that have no recipe. The order of chores, the order of goals and the groups of the closet are there already.
- [x] Measure the closet from its sign: door, floor and height (2026-12-31). It fits the real room.
- [x] “Set up the closet”: Hermione tells her plan, and the agent puts up the chests with their signs (decisions 393, 398, 402). Seen live: all 20 stand (2026-12-31).
- [x] Move the things into the closet, take down the signs outside and pick up the empty chests there. Private ones stay. Seen live: Adam moved about 740 stacks in a little over an hour (2026-12-31). Every load he took arrived. 256 cobblestone were gone from a chest before he opened it: they had become stone in the owner's furnace.
- [ ] Danger and night while somebody is in the closet.
- [ ] Use the owner's auto-furnace near home, at (-84, 65, -720) (asked for on 2026-12-31). Two furnaces run by hoppers, with three double chests and a sign on each: "Unsmelted" on top at y 67, "Fuel" at the side at y 66, "Smelted" at the bottom at y 63.
  - [x] Understand the three signs, and leave the chests alone when sorting and when filling the closet (decision 405). Shown in simulation (2026-12-31), not live yet.
  - [x] Put raw metal into "Unsmelted" and fuel into "Fuel", and later bring what lies in "Smelted" to the closet. No waiting beside it. Seen live on 2026-12-31: fuel goes in and what is done is fetched. The top chest was hidden behind the one for fuel, so no metal went in. They now walk around to another side: Eve filled it that way at 20:36, seen live.
  - [x] Use it before the single furnaces, which are used again when a sign is gone. Count what is in it as ours, like what is in the furnaces now.
  - [x] Find it by its signs, not by fixed coordinates.
  - [ ] Use a second one as well, notice when it is full, and cook raw food in it.
- [x] Get out of water with seagrass or kelp in it. Adam stood in seagrass at 120 62 -813, beside the beach, and did not take it for water, so every attempt to swim ashore was refused (2026-12-31). Shown in a test, not live yet.
- [x] Do not cross the whole land for one short swim after the other (decision 416). On the night of 2026-12-31 Eve walked up to 1000 blocks between coasts for swims of four blocks, and nothing new came of it.
- [x] Get food out of the closet, and do not explore hungry with nothing to eat (decisions 412 and 413). Eve did both that night. Shown in simulation.
- [x] Find out why Eve could not get back over the water at (-829, 63, -400). She sat on a ledge and swam to the foot of the same cliff every time (2026-12-31). Now low banks go first, and no spot is tried twice (decision 418). On a copy of her map the second try is a beach.
- [ ] Verify live: the way back from there, and the swim home when hungry (decision 420). Eve swam home from islets several times on the night of 2027-01-01, but not hungry.
- [x] Verify live: Eve fetches food from the closet when she is hungry. Five bread within 20 seconds, then she ate and went exploring (2027-01-01, `experiment_003`).
- [ ] Verify live: an agent left alone without food fetches or bakes some (decision 469), and comes up by itself after a restart in the mine (decision 470). Shown in simulation.
- [x] "Are there cows on this island?" signed both agents out on 2027-01-02. They now say that they do not keep track of cows, and a question that goes wrong no longer ends the session.
- [ ] Notice cows, pigs and chickens as well as sheep, answer "are there cows on this island", and think of better food than bread: meat to cook, baked potatoes, golden carrots.
- [ ] Both agents often choose the same chore at the same moment; one finds the chests busy and gives up (seen 2027-01-02 with the smelting). The second one should choose something else.
- [ ] Now and then a hunt for wool ends one sheep short with "found no wool" although a sheep is left (simulation `hunt 4`, about 1 in 20 tries, older than decision 469).
- [x] Come back after signing out badly hurt, ten minutes later, and get well first (decision 444). Shown in simulation. Eve left at 02:41 because of a creeper, at (-683, 76, -429), and was gone until the owner started her again at 06:23 (2027-01-01).
  - [ ] Verify live.
- [ ] Find out why Adam looks for a way to the top chests in the closet and finds none: 40 times at (-67, 65, -750), (-70, 65, -750) and (-74, 65, -744) on the night of 2027-01-01.
- [x] Notice that a step of the stairs in the mine is gone, and put it back (decision 442). On 2027-01-01 Adam tried the same way 13 times and gave up, because the map still showed the step. Shown in simulation.
  - [x] Find the right gap also when there is an opening beside it. Eve filled an old hole by the mining room instead on 2027-01-01. Replayed on her map.
  - [x] Verify live: the owner took a step at (-74, 57, -686). Eve put it back on her way up and was out seven seconds later (2027-01-01 11:36).
  - [ ] Verify live: take a step with an opening beside it.
- Learning from being stuck (asked for on 2026-12-31) is now the first milestone under “From scripts to agents that learn and decide”.
- [x] Being teleported while swimming ends the session: the goal is suddenly too far away ("invalid-command", 2026-12-31). He should look around and go on. Shown in a test.
- [x] Let the closet grow when a chest in it is full, and give minerals, soil and mob drops chests of their own (decisions 407 and 408, asked for on 2026-12-31). Seen live: all three were put up, and seeds and plants got another chest each (2027-01-01, `experiment_003`).
  - [ ] New piles along the wall, when every pile is three high.
- [x] Wait when the other one is busy with the chests, and then do what the owner ordered, instead of dropping it ("eve sort" on 2026-12-31). Shown in simulation (decision 415).
- [ ] Call the other agent home for a large job, such as filling the closet (asked for on 2026-12-31).
  - [ ] Caesar judges the size of a job, such as the number of loads, and calls when it is above a limit in `policy.json`. He says so in the chat.
  - [ ] Whoever is called ends the trip safely and walks home. An order from the owner, danger, night and hunger go first. Too far away, it is not worth the walk.
  - [ ] Two at the chests at once. Now one claim covers all of them, so the second one is turned away ("Somebody else is busy with the chests"). Each takes a chest of their own to empty instead, and nobody counts a load twice.
  - [ ] Both through the door of the closet without standing in each other's way.
  - [ ] When the job is done or stopped, both go back to their own work.
- [ ] Mine the way the owner does (asked for on 2026-12-31). The example is at the sign "Mine" at (-76, -51, -576): a corridor two blocks high with the floor at y -52, going south along x -77 for at least 34 blocks. About every four blocks a hole one block high goes in at head height on both sides, five blocks deep, to look for ore.
  - [x] The distances, from the owner (2026-12-31): five deep, because that is as far as one can dig without stepping into the hole, and about four apart, because most ore lies in lumps of 2x2x2. The corridor itself may go on further than the example, which ended at a cavern.
  - [ ] Compare both ways in simulation: ore found for each block dug and for each minute. Agents now dig side tunnels two high and up to 48 long, four to eight blocks apart.
  - [ ] Dig this pattern, with its numbers in `policy.json`. The rules for water, lava and caves hold for the holes too.
  - [ ] Take the sign "Mine" as the place to start from. Another place is already called "mine" (the entrance), so the two need telling apart.
  - [ ] Add the owner's corridor to the mine map, which does not know it yet, so that nobody tunnels into it by accident.
- [x] Take up exploring again as soon as Caesar can widen the limit, instead of resting for up to a day (2026-12-31).
- [ ] Simulate a wider step for tunnels and for caves, and see all three live.
- [ ] Time for a piece of work by interest (asked for on 2027-01-01). Somebody who cares little for farming may leave the field half done. Bartram, a farmer who may join later, goes on until it is done and may make it larger.
  - [x] For farming: an interest in the agent's own JSON file, a time from Caesar in `policy.json`, and a clean stop when it is over (decision 438). Shown in simulation.
  - [x] Verify live: Eve farmed by herself from 08:46 to 08:49 and had enough then. 65 beets and 11 sugar cane, and the rest was left (2027-01-01).
  - [x] The questions for it in a file of their own, `timing.json`, and walked through before every piece of work (decision 438).
  - [x] The same for exploring, with the walk home and a rest from it (decision 439). Shown in simulation.
  - [ ] Verify live: Eve comes home by herself after about 24 minutes, and works at home before she goes out again.
  - [x] The same for mining, the tree farm, sorting and pressing. Shown in simulation for mining.
  - [x] Verify live: Adam ended two mining trips of his own because he had enough, at 12:59 and 13:43 on 2027-01-01.
  - [x] Let somebody who loves mining stay longer than the actions for one trip allow. `timing.json` decides (decision 443). Shown in simulation.
  - [x] Verify live: Adam went by himself at 12:43 on 2027-01-01, dug for about 15 minutes, came up with “that's enough digging for me” and brought 5 diamonds and 8 raw gold.
  - [ ] The same for building, once they build.
  - [ ] Whoever likes the work more goes first.
  - [ ] Who likes it very much goes on to the end, and may enlarge the field when Caesar allows it.
  - [x] Settle with the owner: his orders are always done to the end, Adam has a medium interest in farming and Eve a low one (decisions 434 and 435).
- [ ] Feelings about the owner, later: note which work was ordered and how much the agent cares for it, and let that shape how they feel about the owner (decision 436).
- [ ] Hermione decides when the team moves from wood to stone, iron and diamond, and Caesar plans the work for it (decision 397).
- [x] More variety for the house elves, and colors for all eight explorers (owner with ChatGPT, 2027-01-01, decision 437). Nothing shows them in the game yet.
- [ ] Fairies for Magellan, Columbus, Cortes and Buzz, each in a colour of its own. They hover beside whoever they guide and show who speaks. They look like the fairies of Ocarina of Time, but we draw them ourselves.
- [ ] A house elf for Hermione: a player body of about half the size with a skin of its own, who sorts the chests as an agent. Try first whether the adapter walks, reaches and opens chests rightly at that size.
- [ ] Personality models for SJ, SP, NT, NF and the neutral control (057, 058). Their files are in `knowledge/personalities`, but nothing uses them yet. They come before the bodies of the people.
- [ ] People for the personality tests: one agent with a body and a skin for each of the five.
- [ ] Measure how many agents the PC carries at once. One takes about 400 MB.
- [ ] Decide with the owner when the real world moves over. What was built in the copy stays there.

## Mods and unknown recipes

- [ ] Craft with things that give something back, such as cake with its empty buckets.
- [ ] Smelt and smith by recipes only the server knows. They can only be looked up so far.
- [ ] Join a server with mods that add items or blocks. It may refuse an ordinary client, and the adapter knows only the blocks and items of the game.
- [ ] Learn what blocks drop, which tool they need and whether they hurt, from the server and its mods.

## Workstations and outposts

- [x] Split the code for the mining room, which is the first outpost, into layers, in small steps:
  - What every base has, home included: name, position, safe arrival, chests and their contents, table, furnace, light, storing, fetching and adding a chest when full. A bed later, with spawn points.
  - What every outpost has: its home, what it is stocked with and may keep, what goes back home, when a visit pays, and how its site is chosen and built.
  - What a mining outpost has: dug beside the stairs, away from spawners and water, smelting while he digs, torches and pickaxes, fuel and logs, a stop before the way up.
  - Home adds the farm, the trees and the owner's things. The saved mine and room must carry over.
- [x] Have Caesar count what lies in the outposts too. Coal in the mining room does not count now, so he sends for coal we already have (seen 2026-12-27).
- [x] Eve, a second agent with a body and an account of her own, who explores with her own explorers while Adam farms (decisions 297-301).
- [x] Jump into water from any height and any surface, unless there is no way out down there (decision 302). Shown on the real tree Eve was stuck on, with a copy of the world (2026-12-27).
- [ ] Verify live: Eve jumps from her tree and gets home.
- [x] Get down from a tree on land: cut the leaves underfoot and drop (decision 312). Eve stood on an oak at (-101, 68, -661) until the owner removed the leaves below her (live, 2026-12-28). Shown from nine places on that tree, with a copy of the world.
- [ ] Verify live: Adam or Eve gets down from a tree without help.
- [ ] Keep out of vines on the way past a tree. Eve probably climbed one on to that oak when a walk stalled (2026-12-28).
- [ ] Verify live: Adam and Eve at the same time. Nothing lost from the map, places or chests, no two at one height in the mine, and only one answer to an order.
- [x] Find a spot for the table at home. Without room beside the chest he goes back to the home spot and tries once more. Shown in simulation (2026-12-28).
- [ ] Verify live: the same at the chests in `experiment_003`.
- [x] Caesar no longer sends anyone exploring when all is charted. He leaves it for 4 hours, then longer each time, up to a day. He asked every 20 minutes before (2026-12-28).
- [x] An iron sword for Eve that a creeper or the way home interrupted: try again sooner than after 90 minutes. After a creeper now after 20 minutes (decision 423). Shown in simulation. When the way home fails it still takes longer.
- [x] Stay online when something walks into the place where he wants to put a table or a chest. The session ended there before. He looks again, twice at most (2026-12-28).
- [x] Give an order that had to wait as many actions as any other. Eve's second trip to the mine ended at once (2026-12-28).
- [ ] Let two agents share one large field. Now each takes a crop of their own.
- [ ] Let Caesar hand out orders to a certain agent. Now each session asks Caesar for its own work.
- [x] Hide without digging down, which left shafts and stairs all over the base. He closes himself in with dirt or cobblestone and takes it back in the morning (decision 294).
- [ ] Verify live: a night and a storm behind his own blocks, with nothing left behind, and Caesar counting what lies in the mining room.
- [ ] Let an outpost get another chest when its two are full.
- [ ] Compare the suggestions of the model with the rules (`python -m minecraft_interface.advice`) after a few days of play, then decide whether it may choose. A better model may run on another computer or behind an API.
- [x] Verify craft wooden_pickaxe 1 on Mint, including table placement or reuse, reconnect, and a repeat with no additional consumption.
- [ ] Plan outposts roughly every 500 blocks along the cardinal axes from home. Make spacing configurable and adjust for terrain, travel demand and existing facilities.
- [ ] Propose additional outposts near harvestable resources, transport routes and hazards. Compare travel savings with construction and resupply costs.
- [ ] Have the PM approve sites, upgrades and retirement. Track site ID, safe arrival, dimension, purpose, ownership, supplies and facility checks in shared world knowledge.
- [ ] Link stations to home or outpost IDs. Distinguish shared, permanent and temporary equipment, and require authorization for removal.
- [ ] Grow camps into supply, production and transit sites as demand warrants.
- [ ] Extend stored sites with several purposes and names. Store named sites in world knowledge with dimension, purpose, observed facilities and a verified arrival point. Support assigning and moving home by site ID.
- [ ] Test an ocean spawn, a separate farm site, a relocated base and a scouting trip from an outpost. Preserve the trip origin across home changes. Report an unset home without silently choosing spawn.
- [ ] Compare proposed farm sites against the required active area and the configured world's chunk-loading rules.

## Adaptive acquisition and landscape policy

- [x] Verify a wooden pickaxe order from the depleted azalea site on Mint. Check the route, pickup, table and final inventory after reconnecting.
- [ ] Test alternate viewpoints and elevated access beyond the current level search. Estimate safe return, building cost and removal of temporary structures.
- [ ] Define world-specific protected, production and wilderness zones. Preserve landscapes visible from home and residential outposts. Avoid floating trees, replant and restore disturbed ground.
- [ ] Allow sand mining in designated desert production outposts. Protect structures, roads, foundations and access routes, and record permitted resources, boundaries and restoration rules.
- [ ] Verify biome hints, direction history and a reversible scouting elevation change on Mint.
- [x] Verify stump and overhead pickup independently, then confirm the wooden pickaxe after reconnecting.
- [ ] Compare live current RSS and heap use across repeated four-direction sweeps.

## Adam MVP execution trial

- [x] Verify `create stone_pickaxe 1` on Mint: one connected work order, bounded exposed-stone search, confirmed pickups and stone pickaxe inventory target.
- [x] Extend objective execution to persistent home, return routes, chest storage and supply targets. In daily use live since 2026-12-25.
- [ ] Add safe excavation, tool replacement, survival recovery and interruption persistence.

- [ ] Verify persistent authentication reuse and bounded login failures on Mint.
- [x] Chain local navigation plans for long-distance travel, retaining safe return routes; validate 100- and 500-block journeys. Live on 2026-12-25 he went 384 blocks from home and walked 640 blocks back.
- [x] Eat, fetch food from a seen chest, avoid hostile mobs, shelter at night and resume the interrupted order. Shown in simulation (2026-12-24).
- [x] Verify live that he takes acceptable food from a chest, leaves raw pork, and gets away from a husk (2026-12-24, orders typed in the terminal).
- [x] Dig in at dusk and stay sealed until morning, live (2026-12-24).
- [x] Verify live that he climbs out of the shelter, then comes when called (2026-12-24).
- [x] Verify eating, and resuming an order after danger and after the night, live (2026-12-25).
- [ ] Verify fighting when cornered live.
- [x] Always answer “get food”, also when he already carries his limit or a chest holds nothing he can eat.
- [ ] Look for a chest that is hidden from where he stands, such as behind a furnace or crafting table. Walk around nearby obstacles, or look again from the owner's position.
- [x] Come from up to 64 blocks away, no longer 48 (decision 410).
- [ ] Come when the server does not show him the owner, or from beyond 64 blocks. Consider going to the last place he saw the owner.
- [ ] Fetch food from a chest and heal during a long order, not only before it.
- [x] Find or craft better food: hunt, bake bread and cook raw meat. Bread live, cooking shown in simulation (2026-12-26).
- [x] Refill the shelter hole in the morning. Comes with pillaring up; where he still has to cut steps they stay.
- [ ] Find room for trees: name a tree farm and see live that Adam plants there. The best open ground is around (-48, -688), about 40 blocks from home (2026-12-29). The farm now has a sign at (-57, 64, -723).
- [x] Get to the tree farm after taking saplings from the closet (decision 429). On 2027-01-01 Adam and Eve both stayed inside, looked for trees from there and said there was no room. Shown in simulation.
- [ ] Verify live: "plant spruce" cuts the grown trees at the tree farm first and then plants.
- [x] Caesar takes note of what the owner orders, and of what the other agent is doing or has just done (owner, 2026-12-29). Shown in simulation (2026-12-29). Verify live.
- [ ] Avoid a place where a creeper waits, instead of giving up after three attempts.
- [ ] Rank competing needs by urgency. Assess health, hunger and environmental needs, rank urgency, generate corrective tasks and resume interrupted objectives.
- [ ] Survive more encounters by day. In harsh random worlds with one or two mobs next to him he dies in about one of eleven (`scripts/check_live.py zzz --mobs 160 --seed 200`).
- [ ] Use the atlas for running from danger and choosing a shelter.

### Chunk-based environmental memory
- [x] Define configurable chunk rings and sparse JSON-compatible terrain records.
- [x] Restrict exploration's remembered terrain view to the active chunk radius.
- [x] Incrementally maintain chunk records from verified observations without replaying the entire session log.
- [ ] Apply detail tiers to survey observations and reuse them in stone exploration.
- [x] Chain longer verified local routes and implement strategic navigation on the chart of seen chunks.
- [x] Implement bounded safe staircase excavation with a configurable depth (default five), verified exit and inventory.

### Chunk and shallow excavation follow-up
- [x] Capture current chunk aligned terrain alongside local navigation survey.
- [x] Merge fresh observations incrementally during a task; session log remains authoritative.
- [x] Allow bounded longer level stone search legs using fresh chunk geometry.
- [x] Add bounded staircase fallback and inventory reconciliation for create objectives.
- [x] Verify live excavation, return and stone pickaxe production (2026-12-23, `experiment_002`).
- [ ] Bound retained historical terrain memory, implement ring-specific observation detail and full rolling chunk cache.
- [x] Generalize extended navigation to other objectives and verify long-distance journeys (2026-12-25).

- [ ] Live verify bounded excavation/site retries and inspect rejection diagnostics; retain conservative falling-sand roof checks until safe clearing is verified.

- [x] Add bounded top-down open sand column planning, cardinal direction ranking and relocation fallback independent of new coverage.
- [ ] Live verify visible/reachable top-down cuts and return; add full excavation execution simulation.

### Excavation recovery follow-up
- [x] Preserve confirmed inventory on bounded excavation movement failure.
- [x] Attempt verified ascent and bounded adjacent stone cuts before recovery.
- [ ] Live verify recovery from the interrupted river staircase and complete stone pickaxe.
- [ ] Add safe obstruction clearing or step construction when no verified ascent exists.
- [ ] Persist entrance and traversed steps across sessions; add full execution simulation.
- [x] Plan stationary adjacent foot/head stone cuts and allow crafting table in a verified dead-end alcove with another exit.
- [x] Live verify adjacent stone pickup and underground crafting.
- [ ] Recover to the surface separately.

## Knowledge architecture refactor

Extraction items from the earlier lists are merged here.

- [x] Move recipes, gather rules, block facts, tools and protocol into version-scoped JSON. Rename the executable module to vanilla.py.
- [x] Inventory each rule and map it to JSON or an executable capability. See architecture.md.
- [x] Move production methods, fallbacks, budgets, ranking and search weights into policy JSON, chosen by reusable machinery in ai_agent_core.methods.
- [x] Resolve default, world and agent policy. Validate with shared schemas in Python and JavaScript, and share conformance cases for later languages.
- [x] Add a recipe, change exploration, vary agents and select a world's production method through JSON alone, shown by tests.
- [x] Plan required tools as prerequisites and carry a crafting table before travelling, shown in simulation from an empty inventory.
- [x] Verify live production after knowledge extraction on the owner's account, before switching to the agent account. Stone pickaxe made 2026-12-23, over several orders and with fixes between them. One uninterrupted order from an empty inventory followed on 2026-12-24.
- [ ] Add mod and modpack mechanics scopes when 017 or 019 needs them. The loader accepts another `rules` name and names such as `create:brass_ingot`. Missing: a field for it in the server record, and knowing ore and tools by data instead of by the end of their names.
- [ ] Start Factorio as a project of its own beside Minecraft. Where it goes is in architecture.md, “Another game, or mods”.
- [ ] Add a Java loader against knowledge/conformance when the first Java consumer starts.
- [ ] Let adapter-side excavation follow the agent's tool preference. It currently uses the least valuable tool first.
- [ ] Persist action outcomes, failure conditions and terrain changes; invalidate affected routes.
- [ ] Consult persistent knowledge before planning; verify retention across restarts and isolation/reuse across environments.
- [x] Cross harmless plants, choose another destination after a refused route, and continue without a spare table. Found live, shown in simulation.
- [x] Look directly at nearby trunks, prefer a level stance over a ledge, and give each log its own travel budget. Found live, checked against the recorded scans.
- [x] Dig a staircase before travelling for stone, mine its walls, and step to a clear spot for a table. Shown through the real adapter in simulated 3D worlds.
- [x] Recover drops that land out of reach: press against the trunk, walk to the item, or cut another. Found live, shown with simulated item physics.
- [x] Cut the remaining logs of a tree rooted below the player, dig into a hill instead of along it, and carry the placed table instead of gathering wood for a spare. Found live and in a simulated copy of that tree.
- [x] Step down or up toward a tree seen on another level, and keep heading for that tree. Found live on Adam's account, tested on the recorded ground. Random hillsides with three trees rose from 12 to 18 of 24.
- [ ] Finish hillside orders that still stop: no level table site beside the tree, and drops of two blocks (`scripts/check_full_stack.py zzz --random 24 --trees 3 --hills`).
- [x] Record why a task failed, such as a kick from the server, instead of only the error type.
- [x] Step back to the middle of the block before walking when the body is at the edge of a drop. Tested in simulation.
- [ ] Recover when the body hangs so far over an edge that its center is past the block. Every route is still refused there.
- [x] Place a table on a slope or beside a staircase when two other ways out remain. Found live, tested on the recorded ground.
- [x] Mine cobblestone live from a staircase and return (2026-12-23, `experiment_002`, 3 cobblestone).
- [ ] Verify all of these live (crossing plants already worked). Consider returning to a remembered crafting table instead of making another.
- [x] Remove the circular dependency between minecraft_interface and minecraft_agent_core. `tests/test_boundaries.py` keeps it that way.
- [x] Place another chest when the last full one stands beside a field. He goes to the home spot first (seen 2026-12-27 16:00 UTC, fixed in simulation).
- [x] Verify live: another chest at home when all are full. Placed 2026-12-27 18:42 UTC (`experiment_003`).
- [ ] Split `live.py`. First take out what is the same for any game: hearing orders, interrupting, resuming and finding own work. Then one file for each trade, such as mining and farming. Needed before a second game starts.

## Configuration refactor

- [x] Separate deployment lookups and runtime selection.
- [x] Provide private migration and generalized user service installation.
- [x] Validate migrated settings, service lifecycle and live safety on the deployment host.

## Adam's identity

- [x] Configure and authorize the separately licensed Adam account. Stone pickaxe made on it 2026-12-23, over two orders. Adam has no permission to start the server.
- [x] Verify simultaneous owner and Adam connections. The owner watched Adam on the server 2026-12-23. Signing in twice as Adam disconnects the first session, so watch from the owner account.
- [x] Set `"agent": "adam"` on Adam's player record so knowledge/agents/adam.json applies.
- [x] Preserve experiment_002. In a fresh experiment_003, verify `create stone_pickaxe 1` from an empty inventory. Done 2026-12-24 on Adam's account, one uninterrupted order in a swamp.
