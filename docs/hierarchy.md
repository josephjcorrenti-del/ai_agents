# AI agents · Who does what

Updated on 2026-12-31 from the owner's draft. What is not built yet is marked *planned*.

## Chain of command

```mermaid
flowchart TD
    OWNER["Joe · owner"]
    CAESAR["Caesar · general, plans the work"]
    HERMIONE["Hermione · runs the settlement and its stores"]

    OWNER --> CAESAR
    CAESAR --> HERMIONE

    HERMIONE --> ADAM["Adam · mining, trees, making things"]
    HERMIONE --> EVE["Eve · exploring, farming"]
    HERMIONE -.-> ELVES["House elves · sorting and storing (planned)"]

    ADAM --> AF["His explorers: Magellan, Columbus, Cortes, Buzz"]
    EVE --> EVF["Her explorers: Bell, Baret, Coleman, Ride"]

    classDef owner fill:#475569,color:#fff
    classDef command fill:#991b1b,color:#fff
    classDef administration fill:#7c3aed,color:#fff
    classDef adam fill:#526b36,color:#fff
    classDef eve fill:#1d4ed8,color:#fff
    classDef assistant fill:#bae6fd,color:#164e63

    class OWNER owner
    class CAESAR command
    class HERMIONE administration
    class ADAM adam
    class EVE eve
    class AF,EVF,ELVES assistant
```

The chain says who outranks whom. In the code an order from the owner reaches Adam or Eve directly, and each session asks Caesar for its own
work. That Hermione tells Adam or Eve what to do is built only for the chests and furnaces.

## The team

| Agent | Role | Does now | Planned | Body |
|---|---|---|---|---|
| Joe | Owner | Has the last word. Any order goes before work the agents chose | | His own player |
| Caesar | General | Plans what an order needs, keeps open orders, proposes useful work | A character: an able general with a tyrannical streak | None |
| Hermione | Administrator | Counts and sorts the chests, reads the signs, keeps recipes, places and the map of the mine | The closet, orders to Adam and Eve, elves | None. House elf planned |
| Adam | Leads mining | Mines, explores caves, smelts, grows trees, farms, makes tools. Wants full diamond gear | Building | Player |
| Eve | Leads exploring and farming | Explores by land and sea, farms, tidies up. Mines when told. Wants a diamond sword and keeps her iron armor | Characters and interests of her own | Player with a skin of her own |
| Explorers | Scouts | Say where to search, chart, swim and dig | Fairies that hover beside whoever they guide | None. They speak through Adam or Eve |
| House elves | Helpers | | Sort, store and hand out under Hermione | Half-size player body planned |

## The explorers

Each one watches a direction. What they say in the chat begins with a call in honor of “Hey! Listen!”.

| Direction | For Adam | Call | For Eve | Call |
|---|---|---|---|---|
| North | Magellan | Ahoy! Listen! | Bell | Hark! Listen! |
| East | Columbus | Hear ye! Listen! | Baret | Bonjour! Listen! |
| South | Cortes | Hola! Listen! | Coleman | Up here! Listen! |
| West | Buzz | Houston! Listen! | Ride | Liftoff! Listen! |

The calls stand in `knowledge/agents/<name>.json` under `requests.hail`.

## Principles

- Caesar takes the place of a project manager.
- Hermione stands above Adam and Eve. Each of them leads in fields of their own.
- Role, authority, personality and body are separate. Personality never overrides authorization, nor a safety rule.
- Fairies look like those of Ocarina of Time, and we draw them ourselves.
- Helpers may be entities of a mod instead of signed-in players. Fairies only show who speaks. An elf acts, so it has the same limits as Adam.
- An agent works on its own until it is told to stop. An order comes first.
