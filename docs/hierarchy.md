
# AI Agents — Organizational Structure

## Command Hierarchy

```mermaid
flowchart TD
    OWNER["Joe — World Owner"]
    CAESAR["Caesar — General and Strategic Commander"]
    HERMIONE["Hermione — Settlement Administration"]

    OWNER --> CAESAR
    CAESAR --> HERMIONE

    HERMIONE --> ADAM["Adam — Building and Mining"]
    HERMIONE --> EVE["Eve — Exploration and Farming"]
    HERMIONE --> ELVES["House Elves — Logistics and Maintenance"]

    ADAM --> AB["Building"]
    ADAM --> AM["Mining"]
    ADAM --> AF["Fairy Satellites — Resource Reconnaissance"]

    EVE --> EE["Exploration"]
    EVE --> EF["Farming"]
    EVE --> EVF["Fairy Satellites — Terrain Reconnaissance"]

    classDef owner fill:#475569,color:#fff
    classDef command fill:#991b1b,color:#fff
    classDef administration fill:#7c3aed,color:#fff
    classDef adam fill:#526b36,color:#fff
    classDef eve fill:#1d4ed8,color:#fff
    classDef assistant fill:#bae6fd,color:#164e63

    class OWNER owner
    class CAESAR command
    class HERMIONE administration
    class ADAM,AB,AM adam
    class EVE,EE,EF eve
    class AF,EVF,ELVES assistant
```

## Responsibilities

| Agent | Role | Responsibilities |
|---|---|---|
| Joe | World Owner | Ultimate authority, governance and experiment objectives |
| Caesar | General | Strategy, command, prioritization and resource allocation |
| Hermione | Administrator | Settlement operations, logistics, inventory and coordination |
| Adam | Operational Leader | Building, mining and infrastructure |
| Eve | Operational Leader | Exploration, farming and agricultural development |
| Fairies | Satellite Agents | Reconnaissance, discovery and reporting |
| House Elves | Assistant Agents | Storage, sorting, distribution and settlement maintenance |

## Design Principles

- Caesar replaces the traditional Project Manager role.
- Caesar's personality reflects both his abilities as a general and his potentially tyrannical tendencies.
- Hermione occupies a higher organizational position than Adam and Eve.
- Adam and Eve command their own operational domains.
- Explorers are satellite agents attached to Adam or Eve.
- Fairy explorers are visually inspired by Navi from The Legend of Zelda: Ocarina of Time.
- House elves assist Hermione with settlement administration.
- Personality, authority, role and physical capabilities remain separate concerns.
- Personality does not override authorization.
- Specialist assistants may be implemented as modded entities rather than authenticated Minecraft players.
