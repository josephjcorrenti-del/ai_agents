# AI agents · Phase 0 discussion log

Use the latest approved wording as the starting point and retain compatible earlier details. Unresolved interpretations remain open for review; resolved items are recorded separately. A later proposal does not override an approved decision.

## Potential conflicts

| IDs | Tension | Proposed interpretation |
|---|---|---|
| 005, 013, 020–022 | Retained skill vs current qualification | Keep learned procedures. Reassess eligibility for qualified work when mechanics change. |
| 042–045, 071–073 | Creating a profession vs extending authority | A new profession may combine existing skills. Grant permissions separately through owner policy. |
| 057, 060, 104–105 | Temperament rollout vs full type model | Sample attributes from the active model. Initial experiments need only the four temperaments and neutral control. |
| 106, 109–110 | Stable personality vs development | Preserve the original baseline. Record changes to current attributes separately. |
| 112–115 | Random newcomers vs qualified staffing | Filter eligible recruitment paths before applying weights. Exclude novices when the role requires qualifications and record the effective probabilities. |
| 074, 119 | Immediate stop vs recovery | Stop first. Recover recorded state without resuming revoked or suspended work. |

## Resolved interpretations

| IDs | Tension | Resolution |
|---|---|---|
| 034, 046–048, 102, 106 | World isolation vs personal continuity | Retain personal experience and reusable methods; scope environmental facts to their source world and dimension. See 034, 047, 048, 106 and 152. |
| 085, 088 | Independent services vs shared inference | Knowledge and environment access do not require inference; optional inference uses the common interface. Shared JSON is available independently of agent execution. See 085, 088 and 148. |

The remaining potential conflicts are not newly resolved by the JSON refactor.

## Consolidation index

Each earlier ID points to its surviving decision. Preserve order until the list stabilizes.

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

## Roadmap transfers

See todo-list.md for 015–019, 038–039, 052–054, 057 and 060.

## Approved persistence proposals

121–123 are now recorded in decisions.md.

## Technology follow-up

124, 125, 128 and 129 reflect the owner’s explicit choices. Remaining proposals stay open.

- 126–127 Start with asyncio and measure before introducing another concurrency runtime.
- 130–132 Separate identity, reasoning and presence. Prioritize Steve initially, then visible work near the owner and active projects.
- 133–135 Scale with hardware load, protect gameplay responsiveness and preserve physical continuity.

the owner needs no display while offline. Whether the settlement keeps working remains open. The first test uses an external bot. A server mod would violate 129. Test authentication with a distinct entitled profile before assuming any population size. Do not buy accounts or disable authentication during setup.

## Adapter selection · 141

Mint verified status on both 26.4.1 (779) and 1.21.1 (767). The MCProtocolLib d9aedd58 lab client verified the account but repeatedly disconnected before world entry on 779. The server reported signature mismatch. Root cause remains open. Retain experiment_001 and revisit with a compatible release.

On 767 the original Mineflayer 4.39.1 lab probe spawned, remained for 60 seconds and closed at 214.6 MiB peak Node RSS. The tested account was the owner’s. This measures one idle process. It does not validate movement, simultaneous identities or capacity. Both worlds reported the same seed; the value is private.

The initial lab adapter used temporary authentication state. Decision 147 now permits private per-profile persistent authentication caches outside the repository; 122 governs separation of credentials and source. IDs 127 and 130–140 retain proposal status, as does 126 for broader orchestration.

## Resolved deployment discussion

Server management is host-independent; deployment settings and authority are
separate private lookups. Migration requires explicit owner confirmation of
grants. Knowledge refactoring remains separate.
