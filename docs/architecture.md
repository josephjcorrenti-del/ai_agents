# Boundaries

One repository keeps the first integration changes testable together. Only the Python package and host checks exist today.

| Planned owner | Responsibility |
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
