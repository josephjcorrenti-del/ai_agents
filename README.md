# AI agents

Adam is a player of his own on an unmodified Minecraft server. You talk to him in the game chat, and he farms, gathers, crafts, explores and
looks after himself. Caesar plans, Hermione keeps the records and four explorers choose where to search. They have no body and speak through
Adam. Everything runs on rules and shared JSON knowledge, without a language model.

Run `bash scripts/setup.sh` from the checkout on Mint with Python 3.12 and venv support. The script creates .venv, installs the local package in editable mode using pip and runs tests. Pip may fetch setuptools. No server, model or system package is installed.

Repeat tests with `.venv/bin/python -m unittest discover -s tests -v`. Check a separate Java runtime with `JAVA_BIN=/path/to/java .venv/bin/python scripts/host_check.py`. A missing server runtime is advisory during development.

Start with [TODOs](docs/todo-list.md). Follow [decisions](docs/decisions.md), consult [discussion](docs/discussed.md) for open questions [architecture](docs/architecture.md) for how it fits together and [hierarchy](docs/hierarchy.md) for who does what.

## Orders in game chat

Name the player an agent obeys by adding `"commands_from": "PLAYER_ID"` to the agent's
grant in the private `config/authorization.json`. Without it he takes no chat orders.
In a player session run `join`. The agent stays online until Enter is pressed
on an empty line. Say orders in the game chat, or type them in the terminal, where the name
is optional.

- “Adam, come here” walks to within two blocks of that player and stops.
- “Adam, make an iron sword” works for every known recipe, up to 16 of an item. Hermione has the chests at
  home checked, Caesar works out what is missing, and Adam gathers, hunts, smelts and crafts, one step at a time.
- “Adam, this is home” walks to that player and remembers the place. “Adam, go home” returns there.
- “Adam, get three sand” gathers up to 16 extra wood, cobblestone, sand, coal or iron ore. Wood comes from the tree farm first. With a home set, he
  brings them back and puts them in a chest within eight blocks of it. When the chests there are full he makes another one. Without a home, he keeps them.
  What he makes on request also stays with him.
- “Adam, create a plot for beets” lays out a field with water in the middle and plants what seeds there are. Nothing else is planted there.
- “Hermione, mark this location, there is a spider spawner here” is remembered. So is “Hermione, mark -73 62 -692 as a cave”.
  Ask “where is the spider spawner?” or “what places do you know?”, and say “forget the cave” when it is gone.
- “Adam, go to sleep” works at night and in thunderstorms.
- “Adam, harvest the tree farm” cuts the grown trees, plants new ones in their places and brings the wood home. “Adam, harvest a tree” cuts one.
- “Adam, plant some trees” looks after the tree farm: he cuts what is grown, plants again and brings the wood home. With a sign “Tree farm” he does it there and also cuts wild trees close to it, otherwise near home.
- In a thunderstorm he takes shelter, as at night. With a bed he tries to sleep first, which ends the storm when you sleep too.
- “Adam, make a bed” works the same way. Caesar picks the colour, and Adam hunts sheep for the wool. He spares
  lambs and animals that are named or near a fence. He cuts the natural leaves under a sheep in a tree, and first
  makes a better weapon if he carries everything for it. Every “make” order starts with
  that weapon. Caesar and Hermione speak through Adam, and you may
  address them by name.
- Before each count, Caesar has Adam put the wool and planks he carries into a chest at home,
  and his logs too when he has fewer planks than a bed needs.
- “Hermione, what do we have?” checks the chests at home and lists what is there and what Adam carries.
- “Adam, deposit iron sword” puts one thing he carries into a chest, also what he would otherwise keep on him.
- “Adam, this is the mine”, said while you stand at the top of its stairs, tells him where your mine is. “Adam, go mining” sends him on a trip, and “go coal mining” or “go mining for iron” says what for:
  he takes his diamond pickaxe if he has one, or else stone ones, the most worn first and as many as the trip needs, torches and food from the chests, walks down, takes the ore in sight, then digs a straight tunnel to one side and brings
  everything home. He looks for what the chests hold least of: iron, coal, copper, and with an iron pickaxe diamonds and redstone. He leaves the stairs whole, stays 16 blocks away from a spawner, and turns
  back for lava, water, open caves, creepers, hunger, low health, or when his pickaxes are nearly used up or the torches run out. Cobblestone is dropped only when the bag is
  full. The next trip goes on where the last one ended. When it is dark outside he waits in the mine. “Come here” also works down there.
- “Adam, dig the stairs deeper” makes the stairs of your mine go further down, to the height of diamonds and redstone. “Go mine for diamonds” sends him to dig there. “Go spelunking” sends him to explore the caverns, with a sword and the armour there is in your chests.
- After one safe trip he makes a little room in the mine: a double chest, a furnace and a crafting table, off the stairs near height 20. Caesar takes what it
  needs from the chests at home, and says what is missing. The room gets a quarter of our logs, coal and charcoal, a stack of each at most. With it he digs up to 128 blocks on a trip
  instead of 48. He makes torches and pickaxes there, leaves ore in the furnace while he digs, and brings the ingots home.
- For iron, coal or copper, a “make” or “get” order sends him to the mine first. He comes home as soon as he has enough. Without a mine, or when a trip finds none, he searches the land.
- “Adam, make charcoal” burns logs in the furnace at home. He also does it by himself when coal and charcoal run low, there and in the mining room, and makes torches from it.
- When there is no room for new tunnels, he makes the old ones longer.
- He keeps an iron pickaxe for ore that stone cannot break, such as gold, redstone and diamond. When he knows of some, he takes the pickaxe from
  the chest or makes one from the iron at home. Ore he had to give up gets another try on later trips.
- Stone and iron tools are used until they break. A diamond pickaxe is put aside with 100 uses left, so that you can mend it, and an enchanted one is never used in the mine.
- He also takes ore out of the floor and the steps, and puts cobblestone or other rubble in its place.
- He digs across his tunnels first, four blocks apart, before he starts new ones or makes old ones longer. He hangs a torch where the light level is 1 or less.
- By himself he makes a tool or weapon only when there is material for three. Otherwise he asks, and “Adam, make 1 iron pickaxe” is the answer.
- “Sort the chests” brings what lies in the wrong chest where it belongs, and gathers what fills 16 stacks or more, such as cobblestone, in double chests of its own. Hermione orders it by herself too.
  For a new one he uses an empty double chest without a sign, if there is one. “Sort cobblestone” does it for one thing, from one stack on.
- Put a sign on a chest, on top of it or on the wall above it, to say what it is for. Nothing goes before a sign. One sign is enough for a double chest.
  - `wheat seeds`, or any other item name: only that goes in. What else lies in it is moved out when the chests are sorted.
  - `private`: nobody opens it, takes from it, adds to it or counts it.
  - `seeds`, `logs`, `planks`, `wood`, `saplings`, `wool`, `stones`, `ores`, `ingots`, `iron`, `gold`, `copper`, `tools`, `weapons`, `armor`, `crops`, `plants`, `food`, `blocks` or `non blocks`: all of that kind.
    Several may stand on one sign, such as `wheat and hay`. A thing goes to the chest that is kept for the fewest things: cobblestone to `cobblestone` before `blocks`. A sign that names it also goes before a chest they made for it themselves.
  - `unsorted`: whatever has no chest of its own goes here first. When the chests are sorted, everything that has one by then is taken out again,
    and what lies in chests without a sign moves in while there is room.
  - A sign that says something else changes nothing. Hermione tells you once that she can't read it.
- When all chests with the same sign are full, he puts up another one near them with that sign during the next sort. It takes a little wood for the sign.
- He puts signs on the chests he keeps for one thing himself, so that you can see what they are for.
- Empty chests without a sign are picked up and stored when the chests are sorted, or when you say “pick up the empty chests”. A new chest is left alone for 10 minutes, so that you can put up a sign. Chests in a pile stay.
- Chests may stand on each other, up to five high from the ground. For higher ones he needs a floor or steps.
- He leaves the hole he hid in straight up and fills it on the way.
- When he falls into a hole and finds no way on, he cuts steps out of it by day. From a tree he gets down by cutting the leaves under his feet.
- He digs through sand and gravel in his way, and frees himself when some falls on him.
- What you ask for goes before an old order that he took up again by himself. The old one follows later.
- When something is not in sight he first visits places where he has seen it, then searches in triangles around home: 32 blocks out, 32 sideways,
  straight back, in every direction, then 64, 100, 200 and so on up to 400. Four explorers without a body
  direct this: Magellan north, Columbus east, Cortes south and Buzz west. They skip ground that is already on the
  map, unless animals may have come since or an ore could only be seen from closer. After a long walk without
  success he stops and says so. Ask again and he goes on from there, also after a restart when he has a home.
- “Adam, come here” also works from a field, from a village path, from across the water and out on the water. He
  swims over in daylight when no short way around is known. In the water he waits 20 seconds beside you, then goes ashore.
- “Adam, explore” or “Magellan, chart the island” charts the land first: the explorers send him along the edge of
  what is known, up to 400 blocks from home. Then he swims out, to land in sight first, otherwise up to 128 blocks
  in each direction, and back when there is only water. He starts swimming only in the morning or around noon,
  healthy and fed. From a tree or a cliff he jumps into the water, from any height, as long as he can get out of
  it again. New land is charted too. “Go home” brings him back over the water. When his actions run out he
  says so and goes on by himself later. “Stop” out on the water brings him to land first.
- “Adam, explore east” (or any direction that has an explorer) charts only that side of home, including the water
  there. An order given while he is busy comes next, unless you say “stop”. An earlier “explore” stays on the list for later.
- “Adam, explore the sea” or “Adam, go swimming” skips the land. He swims to the nearest place he has not tried and
  back, then he is done.
- “Adam, work on the farm” tends every field near home. “Adam, harvest the wheat” or “Adam, work on the sugar cane farm”
  tends one. He cuts what is ripe, plants again with seeds he finds or takes from the chest, and stores the harvest at home.
  He knows wheat, beetroot, carrots, potatoes, sugar cane, pumpkins and melons. “Adam, expand the beet garden” makes a laid-out field bigger when there are seeds. What was trampled in a field is hoed and planted again. Fruit is cut from its stem, or in a patch of its kind when the stem was trampled.
- Name places that belong to home: put up a sign that says `Tree farm`, `Beet farm`, `Wheat and beet farm` or `Farm`, or stand there and say
  “Hermione, this is the beet farm”. From then on he plants trees and lays out fields there. “Hermione, forget the beet farm” takes a spoken name back.
- “Adam, make bread” works for most things the game has a recipe for. He takes what is in the chests, harvests or gathers
  the rest where he can, and otherwise names what is missing. “Adam, cook the beef” uses the furnace.
- “Adam, how do you make a piston?” is answered by Hermione, also for things Adam cannot make yet. Hermione keeps the recipes
  the server announces, with those of data packs and server mods, and Caesar plans with them. “Hermione, look up the recipes” reads them again.
- “Hermione, is there raw iron in the chest?” and “How much wheat do we have, Hermione?” are answered from what was there at the last look.
- “Adam, look for seeds” sends him into the grass for eight wheat seeds, which he puts in the chest at home.
- Everyday words will do: “Adam, can you harvest the wheat and then make some bread?” When he does not understand, he
  offers the nearest thing he knows. What you say to him and what he answers is kept in `~/.local/state/ai_agents/talk.jsonl`.
- With a home and nothing to do for a minute, he finds work himself: planting saplings, putting away what he does not need, the farm, bread
  when there is wheat, cooking raw meat, a missing tool, a trip to the mine, or wood and coal when the chests run low. What he did longest ago comes first, but tidying up, a missing tool and food do not wait. He goes to the mine by himself only after one safe trip you sent him on. After a trip that found nothing he waits longer each time. “Adam, any ideas?” lists what he would do, “Adam, make yourself useful”
  starts at once, and “Adam, take a break” or “stop” makes him wait. Any order of yours ends work he chose himself.
  He goes on with such work until you say “stop”, also while you are away. The rules are under `initiative` in `policy.json`.
- “Caesar, there is raw iron in the chest” sends him to look in the chests at home at once. An open order that can
  now be finished goes first.
- He may use a furnace that holds nothing but fuel. He smelts with his own planks and puts that fuel back.
- “Adam, get food” takes up to five pieces of food from the nearest chest he has seen, and nothing else.
- “Caesar, what are you working on?” lists open orders. “Adam, where are you?” and “Hermione, where is iron?”
  answer with coordinates. When he is stuck or gives up, he says where he is without being asked.
- “Stop” and “continue” also work without a name. “Adam, what are you doing?” lists open orders too.
- “Adam, stop” ends any order. He stops within about two blocks while walking, and between
  actions while working. He finishes and climbs out of a staircase first. “Come here” interrupts work.
- How long somebody works on their own is worked out before they begin, by the questions in `knowledge/minecraft/timing.json`. Caesar or Hermione gives the minutes for each kind of work, and the answers make it longer or shorter. How much an agent cares for it stands under `interests` in `knowledge/agents/<name>.json`, from 0 to 1. Your orders are always done to the end.
- When the same trouble comes back three times, an agent tries something else, remembers what helped and shares it with the others (`stuck` in the policy).
- What an agent does on their own is weighed by need, interest, experience, curiosity, time and risk (`deciding` in the policy). Ask “what are you doing” to hear why. `"mode": "turns"` brings the old fixed order back.
- Asked for something they cannot make yet, agents work out a way to it from single skills (`skills` in the game knowledge, `means` in `policy.json`) and go that way by themselves: fetch water, harden lava, dig obsidian, build and light a portal. For quartz they go through it into the Nether, take the nearest ore that is safe to reach and come back (limits under `means.beyond`). Without a way they say what is missing and where it comes from, keep it in mind, and make it when they can. “Where do we get quartz” is answered too.
- Caesar remembers an order until it is done, also after a restart. When Adam has been idle for 45 seconds he
  gets it back. After a failure Caesar waits longer each time, and after five attempts he sets it aside.
  “Stop” pauses it, “continue” resumes it and “forget it” drops it. Without a word from you he resumes orders at
  most five times. After that he goes on with work of his own.

He ignores everyone else. The server's sender ID decides, not the displayed name.
Phrases, replies, range and budget are in `requests` in `knowledge/minecraft/policy.json`.
He walks in daylight only. He plans on a map of what he has seen: every column in his own chunk and the ones
around it, every fourth column two chunks away. The map is kept between sessions. On the way he may drop two
blocks where he can get out again, cross ice, swim short stretches of still water in a straight line, and cut
natural leaves. He starts with three
blocks of water and doubles that when it works, up to twelve. What worked, failed or hurt is remembered,
and he says so the first time. The map, lessons and orders are private files under
`~/.local/state/ai_agents`. He never teleports or runs commands. Straight, level stretches with a clear lane
three blocks wide are walked in one go, also beside farmland and slabs. Next to fluids, hazards and deep drops he
settles on every block.
`scripts/check_live.py` tests orders in simulated worlds.

While he listens, he also looks after himself:

- **Food:** he eats between orders when hungry or hurt. Raw pork, raw chicken and rotten flesh are never eaten.
- **Danger:** he runs from hostile mobs, toward you when possible, then continues the order. With a
  sword or axe and at least 14 health he stands and fights a lone zombie, husk, zombie villager, spider, cave spider,
  silverfish or slime. He
  fights others only when cornered or followed, and never a creeper. Badly hurt with danger close by, he signs out. He comes back ten minutes later
  and gets well first, at most three times in a row (`comeback` in the policy).
- **Night:** at dusk he closes himself in with up to ten blocks of dirt or cobblestone, takes them back in the morning and continues. Without blocks, or without a place for them, he digs a sealed hole three blocks deep.

Distances, food choices and times are in `knowledge/minecraft/policy.json`.

## Offline Minecraft snapshots on Mint

Stop the server cleanly first. Run `bash scripts/baseline.sh "$SOURCE_WORLD" "$VERSION" "$WORLD_SEED"` for a stopped world. Only creation of /mnt/data/minecraft needs sudo. The script stores a world copy with a SHA-256 inventory and independently compares a restored branch. Seed and version come from the server log. The transient session lock is omitted. This does not back up server settings, credentials or the whitelist.

For later snapshots use a fresh destination with an existing parent.

```bash
.venv/bin/python scripts/world_snapshot.py snapshot "$HOME/minecraft/servers/vanilla-26.4.1/experiment_001" /mnt/data/minecraft/backups/run-02 --version 26.4.1 --seed "$WORLD_SEED"
.venv/bin/python scripts/world_snapshot.py restore /mnt/data/minecraft/backups/run-02 /mnt/data/minecraft/experiments/run-02-check
```

Never launch an unverified copy. Interrupted operations may leave partial directories. Inspect them and use fresh target names. A file comparison does not test loading the world in Minecraft.

## Minecraft server status

With the server running, use the bound LAN address from Mint.

```bash
.venv/bin/python -m minecraft_interface.status --experiment "$EXPERIMENT" --player "$PLAYER"
```

The endpoint is resolved from the selected experiment. This sends one Java Edition status request and an echo ping with a five-second overall timeout. The reported latency covers the echo only. A successful query confirms status connectivity. Login, movement, authentication and two simultaneous players require separate tests. The loopback unit test uses a simulated endpoint.

## One-player test on Mint

The typed commands from here on are smaller tools from before the chat orders. They still work, for tests and for looking into a problem.

Use Node 24 and the editable Python installation. From the repository root run:

```bash
bash scripts/check_player.sh
.venv/bin/python -m minecraft_interface.player --experiment "$EXPERIMENT" --player "$PLAYER" inspect
.venv/bin/python -m minecraft_interface.player --experiment "$EXPERIMENT" --player "$PLAYER" walk
```

Each command signs in once. Walk already reports the initial state, so inspect is optional. Disconnect the graphical player first. This controls the configured player’s survival character in the selected experiment and can change its saved position. Choose a safe daylight location with seven clear blocks ahead on flat stone or grass blocks. Stay away from mobs, drops, fluids and other players. The route check covers terrain only. Do not use the baseline world.

### Two agents

Each agent needs a Minecraft account, an entry in `players` with its file in `knowledge/agents`, and one in `authorization`.
Give each a terminal of its own:

```bash
python -m minecraft_interface.player session --experiment experiment_003 --player adam
python -m minecraft_interface.player session --experiment experiment_003 --player eve
```

Restart all of them after an update, because they share files. Eve explores by herself, with Bell in the north, Baret in the east,
Coleman in the south and Ride in the west. She also tidies up, helps on the farm and makes tools she lacks. Adam does the rest and answers
for Caesar and Hermione. One agent at a time works on one kind of crop.

Between these jobs each works on a goal of their own: iron armor and a sword, diamond gear, chests in place of lost ones, or land nobody has seen yet.
Eve likes new land best, Adam armor. Of diamond gear Adam wants a pickaxe, a sword and full armor, Eve only a sword. Tools go before armor,
and a piece may cost at most a quarter of our diamonds. What you order has no such limit. Diamond armor takes the place of iron, unless that is enchanted.
A goal that nothing more can be done about is put aside for a day. Ask “Adam, what is your goal?”, or say “Adam, set yourself a goal” or “Adam, forget your goal”.
“Adam, what are you doing?” also tells what he chose himself.

Two agents can work in the mine at the same time (`mine.crew`). They share its map, dig at different heights, and take turns in the
mining room. By themselves they go for different ores. Eve goes mining when you tell her to.
“Empty the mining room” sends either of them to bring home what was mined. Wood, some coal, torches and tools stay there.

### A language model that gives advice

With a private `config/inference.json` (see the example) a model that Ollama serves is asked which job it would do next. The rules still
decide. Its answer is written down beside theirs. Compare them with `python -m minecraft_interface.advice`. Name the model your other
programs use, or Ollama keeps swapping them. Without that file no model is asked.

Private configuration uses four JSON files in config/ (or --config-dir):
servers, experiments, players and authorization. Copy the corresponding
`.example.json` files only for a new deployment. Examples grant no authority.
For an existing deployment use `scripts/migrate_configuration.py` with the old
local JSON, explicit --server, --experiment, --player and --server-directory.
The migration retains the original and refuses to overwrite existing files.
Only after confirming the original authorized target and identity, add
--authorize-trial and --authorize-start as applicable. All player and offline
planning commands require --experiment and --player. Authentication cache and
session logs retain their existing locations. Never share device codes.


The default route selects the first clear direction in north, east, south, west order. Specify --direction east to restrict travel. The bot checks level footing, clearance and braking room. It releases forward before the target and verifies eight settled physics ticks. Ctrl+C cancels. A blocked route or server correction fails the run. No retry, digging, jumping or teleporting. For no-clear-route, reposition manually and disconnect before retrying.

For an independent check, run the Minecraft server console command `list` before the test. After the probe disconnects, reconnect through Prism and compare the saved position in F3 to the final state. Alternatively check the server's next login coordinates. A change in position after an interrupted run can persist.

### Route observations

Any whole block carries Adam unless `unsafe_floor` or `hazard` in the knowledge names it. Slabs and stairs are not floor yet.
A clear floor does not guarantee a clear route. The adapter still checks feet and head clearance.

Each scan with a known dimension records the starting coordinates and route reports locally.
Repeat inspect at the exact same position to compare directions for that server, configured
world label, version, dimension and username. Change the label when replacing a world.
Older sessions without scans are skipped. History never overrides a live check.

### Reuse sign-in during a test session

Run `python -m minecraft_interface.player --experiment "$EXPERIMENT" --player "$PLAYER" session` in an interactive terminal.
Enter `inspect` twice, one command per prompt. The first command starts Microsoft login.
The second can reuse the persistent profile cache. Microsoft may require another sign-in.
Use `walk east` for a bounded walk or `exit` to finish. Each command checks the server,
joins, validates the profile and disconnects. Keep the same profile disconnected in Prism.
The prompt expires after 15 minutes idle. Authentication tokens remain on disk, protected by user-only permissions, not encrypted by the application. To clear them, exit all agent sessions and remove ~/.local/state/ai_agents/auth. Never include this directory in repository archives. Use `create stone_pickaxe 1` for a connected production objective.

### Survey nearby terrain

Run `python -m minecraft_interface.player --experiment "$EXPERIMENT" --player "$PLAYER" survey` or enter `survey` at the session prompt.
The 11 by 11 map samples loaded columns within five blocks of the player's block.
North is up. East is right. The center marker hides one cell only on screen.
Rows and center coordinates are saved in the session log alongside the scoped observation.

Each cell is relative to the starting feet level. A plus or minus means a candidate
surface one block higher or lower. A gap means two air blocks below that level.
Unknown includes missing data and unsupported shapes. Hazard markers cover known
examples only. The survey does not check the entire player footprint or plan a path.
It sends no movement commands. Existing walk checks still apply.

### Preview a route offline

Run `python -m minecraft_interface.plan --experiment "$EXPERIMENT" --player "$PLAYER" 22 -6` with absolute block X and Z.
The command selects the most recent valid successful survey in log order for the
configured host, port, world, version, username and dimension (default overworld).
Check the printed timestamp and center. The player may have moved since that scan.

A* searches four directions at the surveyed height, using only level cells.
Steps connect block centers. They are not walk commands. The preview cannot verify
live clearance, the player's current offset, braking space or the full footprint.
It never signs in, moves, or changes the history. Run a fresh survey to update it.

### Controlled navigation

At the interactive session prompt run `survey`, then `navigate 22 -6` only if that is
your intended absolute X/Z target. This command moves the configured player in survival.
It plans from the latest matching overworld survey, checks the starting block and
preflights every leg. It allows at most ten level steps. Harmless plants without collision may be crossed,
and clear ground is preferred. Berry bushes, wither roses and unknown cells stay blocked.
Each waypoint aims for a block center. The adapter checks terrain during movement,
stops between steps and cancels on detected damage or a server correction.
Use Ctrl+C to cancel. A failure can leave the player partway along the route.
Inspect and survey again before retrying. There is no rollback.

### One alternate route

If terrain blocks the initial check or the next step while stationary, Adam takes a
fresh survey and disconnects. Python may try one different level route to the same
destination, sharing the ten-step budget across attempts. The new connection checks
the current block, health and route again. Both attempts are logged separately.
A second obstruction, unchanged path, unavailable path, mid-step interruption,
damage, cancellation or server correction ends the command. A simulated obstruction
in scripts/check_bridge.py tests the detour without changing the live world.

### Block memory and offline map

Run `python -m minecraft_interface.world_map --experiment "$EXPERIMENT" --player "$PLAYER" --plan 22 -10` to preview from the last
recorded block. Add `--from-block 13 0` for a hypothetical starting point.
Both pairs are absolute X/Z coordinates at the last recorded Y level.
The map rebuilds from successful surveys in sessions.jsonl in append order, scoped
by host, port, username, world label, version, dimension and survey height.
New samples supersede overlapping cells, including unknowns. A transition from unknown
to known counts as a discovery. Only transitions between different known classifications
count as changes. These are observations, not proof of a physical change.

Block recognition rounds down on every axis. Route comparisons still require an exact
position because different footprints can yield different results. Map previews may
exceed ten steps. Live navigation remains limited to a local survey and ten total steps.

### One-block elevation trials

In a session, `up west` jumps onto an adjacent full block and `down east`
steps onto an adjacent surface one block lower. Use a cardinal direction.
Start on level ground within 0.15 block of the center. The adapter checks
both columns, headroom and landing support. It releases controls on cancellation,
damage, changed terrain or a server correction. Gravity and momentum still apply.
Inspect after landing. A new survey is needed before planning from that position.

After surveying, `python -m minecraft_interface.plan --experiment "$EXPERIMENT" --player "$PLAYER" 14 -2 --elevation`
previews possible single-block elevation changes from the latest survey.
These waypoints require live clearance checks. The normal planner and
automatic navigation remain level-only.

### Offline task exercise

Run `python -m minecraft_agent_core.travel --experiment "$EXPERIMENT" --player "$PLAYER" 20 -2` after the west ledge return.
Repeat with `--obstacle 18 -2` to place a surprise obstruction in a private copy
of the merged map. The exercise starts at the last recorded overworld block.
It attempts at most ten actions including one possible retry, checks the simulated
position after each step and prints the run history. It cannot issue live commands,
sign in, change saved observations or simulate player physics.

### Live travel task

Inside `python -m minecraft_interface.player --experiment "$EXPERIMENT" --player "$PLAYER" session`, enter `travel 20 -2` to request
movement to absolute overworld block X=20, Z=-2. This moves your configured player.
The task surveys afresh, plans on level ground within that survey, executes at most
ten steps across up to two routes, then reconnects to inspect arrival. A new login
must confirm the destination within 0.25 block of center after movement. Starting
in the requested block skips movement. An unsafe or unreachable target stops the task.
Ctrl+C cancels. Failure can leave the player partway along a route.

The start and final task history are written to ~/.local/state/ai_agents/tasks.jsonl.
Match task_id in sessions.jsonl for the individual connections. A forced shutdown
may leave only the start entry. No task resumes automatically.

### Resource scouting

Run `resources` at the interactive prompt. The adapter counts supported surfaces
in the same 11 by 11 area as a survey. It reports dead bushes at foot height and
red sand one level above the current floor as initial candidates. The player
summarizes the shortest level approach to an adjacent block for each type within
ten steps. These are loaded terrain observations. A candidate can be out of sight,
unsafe to remove or yield nothing. No movement, digging or collecting is requested.
Scans are saved under resources in sessions.jsonl. Use survey to refresh navigation.

### First red sand trial

The interactive command `gather red_sand 1` authorizes one dig on the selected,
authorized experiment. Confirm the server is running the intended save.
The configured world label is not a server-side check. A fresh scan picks the
nearest reachable raised red sand or an eligible adjacent floor block. The adapter checks the approach,
support, neighbors, empty hand, sight and reach before digging. Adam waits beside
the block for pickup. He never retries a dig or chases a missed drop. A separate
login must confirm air at the target and exactly one extra red sand in inventory.
Failure after a dig can leave a changed world. Inspect before issuing another task.

### Inventory and crafting prerequisites

Run `python -m minecraft_interface.player --experiment "$EXPERIMENT" --player "$PLAYER" inspect` once after installing this change.
Successful player actions save summed item names and counts in the existing session log.
A previous red sand delta is insufficient for reconstructing the full inventory.

Run `python -m minecraft_agent_core.supplies --experiment "$EXPERIMENT" --player "$PLAYER" crafting_table` offline to generate a
dependency chain from the latest matching snapshot. Check the printed timestamp.
Inventory may have changed in another client. The preview recognizes existing tables,
mixed vanilla planks, basic logs, Nether stems and bamboo blocks. It omits stripped
wood and other recipe variants. It assumes a suitable tree must be located when
supported ingredients run short. It does not locate trees, reserve items, move,
harvest, or craft. No new dependency or sign-in is required for offline previews.

### Configured server on demand

Stop the old service and any manually started server cleanly. Install the new
user service using `python scripts/install_server_service.py --experiment "$EXPERIMENT" --player "$PLAYER"`.
The installer does not start or enable it. Use `ai-agents-$EXPERIMENT-$PLAYER.service`
with `systemctl --user start`, `stop`, `show` and `journalctl --user -u`.
The supervisor sends `save-all flush` and `stop` on shutdown. Startup requires
an explicit bound grant, matching properties, an existing unlocked world and
an available port. The 120-second readiness limit and protocol check remain.
Do not run two services for the same server directory.

### Agents that stay in the world

Agents can run as user services next to the server, without a terminal. Leave the terminal session first, for only one of the two can use an account.

```bash
python scripts/install_agent_service.py --experiment "$EXPERIMENT" --player adam
systemctl --user start "ai-agents-$EXPERIMENT-adam-agent.service"
journalctl --user -u "ai-agents-$EXPERIMENT-adam-agent.service" -f
```

The installer does not start or enable it, and the service never starts the Minecraft server. It waits while the server is down and signs in again when it is back.
After an agent left to stay alive it comes back ten minutes later, at most three times in a row. It stays out when somebody else signs in with the account, and after five failed sign-ins in a row. `stop` signs the agent out.
A new Microsoft sign-in takes a terminal session.

### The closet

Build a room with walls all around, a wooden door and at least three blocks of height, and put a sign that says `closet` beside the door, within `home.range` of home.
“Set up the closet” makes Hermione measure it, tell her plan and have the chests put up with their signs, in the order of `closet.order` in the policy.
Each group gets places of its own, up to three high, with a free place between them. Once all of them have their signs, the signs on the other chests at home count no more: the agent carries everything over,
takes those signs down and picks up the empty chests. Private chests stay as they are. This takes many trips. He goes on until it is done or somebody says stop.
“Fill the closet” goes on with it later.

### A furnace that runs by itself

Build furnaces that hoppers fill and empty, no more than `home.near` from home, and put a sign on each of the three chests: `Unsmelted`, `Fuel` and `Smelted`.
Agents then bring raw metal and fuel there when they smelt, and fetch what is done later. They fill no other furnaces while all three signs are there, and never tidy these chests.
The words are in `signs.smelter` in the policy.

### Change settings while they play

An agent looks for changes in `knowledge/` every five seconds while it has nothing to do, and takes them over between two pieces of work. It says so in the chat.
Files with a mistake are refused, and the agent keeps the old settings and tells why. Limits in the code hold whatever the files say.
A new name, another council, the distance at which it leaves for a monster, the words it leaves with and all program code still take a restart.

### Check crafting table supplies

In a player session run `check crafting_table`. One fresh resource scan supplies
both inventory and terrain. Adam reports a held table, sufficient ingredients,
a possible log with a level approach, or a local shortage. The scan considers
unstripped recipe logs at foot height within the 11×11 survey. It cannot tell
whether a log belongs to a tree or a building. No movement, digging or crafting
is authorized by this check.

### Bounded exploration on Mint

In a player session, `explore logs` moves the signed-in player in the selected experiment.
It scans first, then takes at most two level routes of up to five steps each,
rescanning after each leg. It leaves the player at the last stop. It never digs.
Each destination seeks new 11×11 survey coverage using the player’s stored
terrain at this height. Only the current scan supplies routes for live validation.
A successful report can include zero sightings. A sighting is a supported log at
foot height, with no claim about whether it belongs to a tree or a building.
Run `check crafting_table` there to assess a possible approach.

### Round-trip scouting

Use `scout logs` in the Mint player session to return to the block where this
search started. Both search commands rank paths to new terrain by progress toward
leaves or logs one to six blocks above foot height, then coverage and distance.
Elevated wood gets twice the weight of foliage. Clues do not count as sightings.

The round trip adds up to ten return steps. Adam reverses completed outbound
legs, checks each against live terrain and rescans after each arrival. A blocked
return or changed position stops the task wherever Adam is. Use `inspect` to
check his position. The final task record includes the start, planned reverse
paths in X/Z order and the search report. These are historical observations,
not authorization to resume interrupted travel.

### Forward vision

Run `resources` to check the current position, inventory, daylight and forward
view without walking. Bearing is clockwise from north. Each resource scan samples
a level 90° horizontal fan out to 24 blocks, 30° above and below the horizon.
It follows yaw, ignores pitch and stops rays at unloaded cells, collision shapes
and foliage. Sampling can miss small targets. Up to eight log and eight leaf
blocks are reported, nearest first in each group.

Exploration uses visible clues for direction and confirms local foot-level logs
against the view. The 11×11 square remains available for terrain and supply checks.
New outbound exploration legs require confirmed daytime at planning and departure.
This does not detect mobs or guarantee a safe return. A death recorded with a
scoped observation invalidates stored position and inventory. After manual play
or respawn run a fresh resources scan before relying on offline memory.

### Revisit a log

Run `python -m minecraft_agent_core.recall --experiment "$EXPERIMENT" --player "$PLAYER"` for the latest supported log seen
both locally and in forward vision for the configured player and overworld.
In a Mint session, `revisit log` checks a fresh level route to the saved viewing
block and can move up to five steps in daylight. Adam stays there. After travel
a new connection must see the same block type and coordinates in both scans.
Turning away cannot erase memory. An unconfirmed sighting stops the task.
No harvesting, automatic return or assumption of reach is involved.

### Approach a remembered log

In the Mint session use `approach log` with a remembered foot-level log visible
in the local survey and forward view. Adam chooses an adjacent standing block
within ten steps and at most one climb or descent. Each movement requires daylight,
the expected starting block, the original target and live clearance. A fresh
connection checks the final position and aims at the exact log to confirm sight.
Adam stays there without digging. If interrupted, inspect before moving again.

### First oak harvest

In an authorized experiment, `gather oak_log 1` authorizes one bare-hand dig at the
unique adjacent oak trunk. It normally removes the log one above the base.
With an observed air gap there, Adam can take the visible log two above
the base after rechecking the gap, vertical logs and overhead cover. The
base remains intact. Use only at
the intended tree. Geometry cannot distinguish a tree from a build. Adam
stays put, checks daylight, vertical trunk, footing, neighbors and aim,
then verifies air and exactly one more oak log after reconnecting. If pickup
is uncertain, inspect the inventory and site before any further action.
No automatic retry, crafting or movement.

### Gathering orders

Use `gather <resource> <quantity>` in the Mint session. Quantities are additional
items. Vanilla 1.21.1 supports 1–4 sand, red_sand, cobblestone, coal or raw_iron and one supported tree log per order.
Sand and red sand prefer a raised block with a level approach. As a fallback,
Adam can cut one adjacent surface block from stable footing. He checks
the retained footing, a clear step back, the sides and bottom of the cut,
and the block under his cursor. He keeps the center support. If direct pickup
fails and a new matching single item is inside the cut, Adam can step down
once and climb back to the starting block, even if the drop disappears.
He checks jump clearance before digging and again during descent. The harvest
reports `direct` or `recovered`. Neither path retries the dig. A successful ground pickup also requires
a fresh survey showing the one-block depression on reconnect. If the player
overlaps the cut, the route checker can allow retreat directly away from it.
After a missed pickup, inspect inventory and run resources before any new order.
The agent may walk up to ten steps per pickup. It can select an empty hotbar
slot. Every dig requires daylight and a new scan, then an independent pickup
check. A partial order keeps confirmed items. Request only the remainder after
inspecting the inventory. A new order does not resume an interrupted one.

### Crafting table inventory targets

Use `craft crafting_table N` with a total inventory target of 1 to 16.
With one table in inventory, `craft crafting_table 2` makes one more.
Repeating the same target stops after inspection once the target is met.
Wood searches are limited to the logs the plan needs plus two.
It uses an existing table, four matching planks, or a supported wood input
before searching for a supported tree. The installed recipe list uses a single plank type
per table recipe. A mixed-only stack can pass the read-only vanilla prerequisite
check but block this command.

With insufficient wood, the table order can scout for a single log as
described below. It leaves Adam near the tree. Use
`check crafting_table` for a read-only check. Crafting requires daylight,
a free slot, survival mode and an exact inventory match. After each recipe
Adam reconnects to verify all inventory counts. Inspect after an interruption.
The table order keeps its output in inventory.

### Wooden tools and workstations

Use `craft wooden_pickaxe 1` or `craft stick 4` in a Mint session.
Targets are total inventory counts from 1 to 16. Sticks come in batches of four.
The planner expands the selected wood recipes, accounts for leftovers and
replans from confirmed inventory. With a table available, two oak logs supply
a pickaxe with three planks and two sticks left. Starting with no table or
materials requires three logs. A different wood species can supply the sticks.

A pickaxe order can move, cut logs and place one permanent table. Each wood
search uses four directions and skips depleted trunks. The search limit is
the number of logs the plan needs plus two. The travel budget below is shared
across the entire order. Work completed before a stop remains in the world.

Adam checks for tables within five blocks along each horizontal axis and
one block vertically. He checks line of sight and reach again before use.
An existing table can trigger a level approach of up to ten steps. If no
table is found nearby, Adam can place one on a clear adjacent site, reconnect
to confirm it, and use the 3×3 grid. He leaves it there for reuse. Station
observations share the local session journal by server, version, world and
dimension. A remembered position is a hint. Distant facilities do not
trigger travel. Outposts remain future work.


### Adaptive wood searches

During a crafting order Adam may scout for up to 12 level legs of at most
five steps each, rescanning on arrival. Each selected log can also require
an approach of up to ten steps. The shorter `explore logs` and `scout logs`
commands keep their two outbound legs. Only scout requests a return journey.

These searches sample four directions up to 64 blocks in loaded terrain.
The ordinary resources view remains directional. Visible foliage clusters
suggest possible sources. Prior fruitless views reduce their weight, and
spent or obstructed trunks discount nearby canopy clues. The shared session
journal supplies observations scoped to the player, world, server, dimension
and version. A fresh usable trunk can supersede an earlier depleted sighting.

A local cut takes priority over speculative travel. The planner ranks eligible
cuts by approach cost, matching stock, elevation, yield and pickup difficulty.
It can use single trunks of oak, spruce, birch, jungle, acacia, cherry, dark oak
and mangrove when the cut meets clearance rules. It skips dense trunks.
For overhead logs three to five blocks above the feet, require nearby dry
foliage, a clear drop to a supported level cell and a live sight check.
Recheck from directly underneath before digging. No leaf clearing or building
for access. After an uncertain dig or pickup, stop and inspect before retrying.
An order may leave Adam away from the starting point. Landscape and outpost
policies are still backlog items.

### Live scouting during crafting

Each crafting order allows up to twelve scouting legs of at most five steps
alternating with fresh scans. The planner has ten seconds between actions.
Each search shares a connection. Closing input ends it. The bridge accepts
scans and daylight-only scouting movements. Up to four legs may each be
one reversible elevation change. The next scan must verify the landing. When a trunk was seen on
another level, Adam walks to a step that leads there and keeps to that tree until nothing leads
closer. `wood.step_detour` in the policy limits the extra distance. Harvest, crafting and their
independent verification still use separate connections. A step event
reports one completed action. Its elapsed time and peak RSS cover the
scouting process so far.

When local exploration stalls, Adam may cross known level terrain toward
a mapped edge. Only a short leg within the fresh survey is authorized.

### Biome and remnant checks

The four-direction sweep also samples loaded biome data at eight bearings
and distances of 8, 20, 36 and 56 blocks. These samples can extend beyond
visible terrain. A woodland biome suggests a direction and does not establish
the presence of a tree. Scans record which local directions yielded possible
wood. In sparse biomes a nearby checked rise can offer a better view. Scouting
steps record current RSS and JavaScript heap use in KiB alongside peak RSS.

A saved stump with a matching overhead log can suggest a return visit. Only
live observations can authorize harvesting. A crafting order may remove a
supported vertical stump if its sides are clear and a matching crown with
dry foliage remains three to five blocks up, with air between. Adam checks
pickup and inventory independently, then evaluates the overhead cut from
the new surface. Either cut can fail separately. A partial order keeps its
confirmed items. Check inventory before retrying the original total target.

Wood scouting remembers overhead logs above level ground, including clues from older surveys. A clear drop with an obstructed side view can prompt a closer inspection. Adam must confirm the log from directly below before digging. Live biome names use the server's registry order when available.

### Local stone mining

In a player session, use `resources` to see usable pickaxes and local stone candidates.
`gather cobblestone 3` requests three additional drops (1–4 per order).
`craft stone_pickaxe 1` targets one in inventory and can mine missing cobblestone.
A normal wooden or stone pickaxe with at least two uses left is required for mining.
The planner prefers raised stone, then shallow floor cuts with support and a way back up.
It stays within the current 11×11 survey per cut and checks the approach before moving.
`gather` and `craft` do not tunnel, search distant biomes or recognize protected builds.
Use in a designated test area. Each cut must be confirmed after reconnecting, including
the expected inventory change and one use of tool wear. If interrupted, inspect first
and request only the remaining additional drops. Craft orders can be reissued as totals.
Tools are planned like any other prerequisite. `create stone_pickaxe 1` from an empty
inventory gathers wood, makes a table and a usable pickaxe, then uses stone exposed nearby
or digs a staircase of up to five steps, mines the walls at the bottom and climbs back out.
If he cannot dig there, he picks up the table he placed before looking elsewhere. He never
breaks a table he did not place. Worn-out pickaxes do not count.

### Change what an agent knows or prefers

Recipes, strategies, budgets and preferences are JSON files in `knowledge/`. See
[architecture](docs/architecture.md#shared-knowledge). Invalid files stop every command
before sign-in. After a change run these checks:

```bash
.venv/bin/python -m unittest discover -s tests
npm test --prefix adapters/mineflayer
.venv/bin/python scripts/check_full_stack.py --random 20
```

The last one runs whole orders through the real session and adapter code in a simulated 3D
world, so run it before a live test. It never contacts a server and logs to a temporary folder.

`tests/fixtures/golden_traces.json` records Adam's simulated actions. If a policy change is
meant to alter them, run `.venv/bin/python tests/test_golden_traces.py --record` and review the diff.
