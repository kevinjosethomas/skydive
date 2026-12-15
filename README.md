# Skydive

Independent Skydive interoperability research for macOS. This project has no affiliation with OpenAI.

## Run a simulation

[Build and install the Python wheel](docs/client.md) on Apple silicon, then run `skydive-canvas grid` or `skydive-canvas sensors`. The compiled canvas displays an observation and returns one of your allowed actions to Python. The desktop participant must choose a button in the visible window.

**Verified locally.** Computer-use clicks completed both simulations. The Skydive-driven trial received no decision. The separate Swift decoder covers part of the inferred inbound schema. No direct Skydive backend connection or byte parity has been demonstrated.

## Protocol research

| Question | Research |
| --- | --- |
| What does the desktop decoder read? | [Inbound command batches](docs/inbound-decoder.md) · [Partial JSON Schema](catalog/commands.schema.json) · [Static name mappings](catalog/decoder-names.json) |
| Is the Connection Log visible? | [Menu and settings checks](docs/log-access.md) |
| Does the Codex CLI supply the missing schema? | [Standard and experimental app server check](docs/app-server.md) |
| Do public Live or Realtime schemas match? | [WebRTC setup and event comparison](docs/public-transport.md) |
| What can the connection log actually show? | [Controller, data flow and serialization evidence](docs/connection-log.md) |
| What did the earlier network capture establish? | [Observations and limitations](docs/observations.md) |
| What types and names did the client retain? | [Event model](docs/event-model.md) · [Type catalog](catalog/types.json) · [Candidate mappings](catalog/evidence.json) |
| How are the types encoded or decoded? | [Serialization analysis](docs/serialization.md) · [Protocol conformances](catalog/coding.json) |
| What would prove client compatibility? | [Parity checklist and offline comparison](docs/parity.md) · [Validation plan](docs/validation.md) |

## Evidence rules

- **Observed** means a sanitized result from an earlier local capture. **Static** means a declaration or literal present in a specific build. **Documented** means a published specification or product statement. **Inferred** identifies an interpretation that still needs a test.
- Results are build-specific. Record the app version, evidence source, competing explanations and validation status for each change. Correct the existing claim when evidence changes.
- Keep all user data, product binaries, transcripts, credentials, raw logs, recordings and packet captures outside this repository. Use invented examples for tests.
- Use pull requests. No deployment, live traffic, or credentials are required to review this work.

## Research log

**2026-12-14** · Established a baseline for build 26.1213.1002518. Identified the distinction between the app's log presentation, the transceiver's event bytes and its decoded command objects. Corrected the app event count from 18 to 17.

**2026-12-14** · Resolved the command tuple, optional fields and diagnostic types. Recorded 68 selected type records and ten candidate event mappings. No data channel sample was available to test these mappings.

**2026-12-14** · Compared 53 transceiver types with Swift conformance records. The command model and its coding keys have zero property names in common. Added an offline comparison with a build mismatch check.

**2026-12-14** · Checked the idle app menus and compared [two successful negotiations](catalog/negotiations.json). The second included an additional Boolean transport field. The raw message view remains unverified.

**2026-12-14** · Added a message comparison tool and defined acceptance checks for desktop parity. Only synthetic examples have been compared.

**2026-12-14** · Checked the menus during an active voice session and generated both Codex CLI schema profiles offline. Neither exposed a supported Skydive message export.

**2026-12-14** · Matched both filtered HTTP answer shapes to the public Live example. Neither public reference contained any of the 15 candidate Skydive event names.

**2026-12-14** · Added a strict check for WebRTC text and binary message kinds. Existing captures have no such labels.

**2026-12-14** · The [third negotiation](docs/observations.md#third-successful-negotiation) repeated the second filtered request shape. Key order differed in 13 of 15 multi-key objects.

**2026-12-14** · Recovered 106 string mappings from the compiled selectors and traced the command batch decoder. Published a partial offline schema.

**2026-12-14** · Cross-checked all 106 names against separate string tables and traced the nested command prefix and typed reads for 11 kinds.

**2026-12-14** · Added the [Swift package and Python desktop adapter](docs/client.md), two bundled simulations and an offline command batch decoder.

## Check the catalog

Run `python3 -m unittest discover -s tests -v` with Python 3.10 or later. Install `jsonschema==4.26.0` to include the four optional synthetic schema tests. These checks validate internal consistency and compare the catalog with summarized observations. They do not test any live service or require a Skydive installation.
