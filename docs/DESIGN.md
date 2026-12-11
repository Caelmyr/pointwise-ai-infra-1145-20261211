# ParityDock implementation guide

ParityDock transfers inference tensors after inspecting a sealed set of recorder facts. A shadow capture has its independent tensor roster, parity exception pulses, and the hardware busy log for the same capture clock. A customer sets an inclusive risk limit on each submitted package. Worker receipts preserve the actual bytes copied out of the roster.

| Package | Responsibility | Production operation |
|---|---|---|
| `roster` | Merge independent tensor identities and seal sources for a run | `slots`, `seal`, `roster` |
| `recorder` | Validate pulses and expose the occupied hardware clock spans | `capture-busy`, `capture-marks`, `clock-window` |
| `bounds` | Show identified findings, per-bank totals and dashboard | `diagnose`, `finding`, `evidence` |
| `proposal` | Inspect thresholds and bind eligible work to a frozen ticket | `compare`, `book`, `support` |
| `manifest` | Stage a ticket and trace supplier amendments by revision | `stage`, `withdraw`, `revision` |
| `handoff` | Submit packages to physical work channels and index deliveries | `dispatch`, `shift`, `queue`, `receipt` |
| `reader` | Read and verify bytes, then acknowledge original package digest | `fetch`, `confirm`, `trace` |

The CLI and standard-library HTTP server share the action dispatcher. Each operation runs in a single SQLite transaction. A write operation begins with an immediate transaction so amendments and dispatch against the same load revision cannot interleave. A dispatch atomically writes the original packet, moves the load to the assigned state and records its tensor identities. The write transaction rolls back on a domain fault. Dispatch re-grades the load's current members against the sealed pulse and busy evidence before transfer, so an amendment that breaks the inclusive limit rolls the whole package back; the frozen ticket stays untouched. `shift` composes `book`, `stage` and `dispatch` inside one transaction for a whole duty request, persisting the intent so retries are idempotent and a conflicting reuse of the dispatch identity fails. The reader follows the stored material and checks its digest independently of staging.

The snapshot layout favors a single capture-station process and small concurrent requests. `bench` measures load and diagnostic performance from generated rosters. `fuzz` compares sealed findings between an intact roster and randomized short, overlapping shards. There is one upstream roster fact per bank and tick, and a physical pulse is accepted only when its identity and position match.
