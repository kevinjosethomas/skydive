# Skydive

Independent interoperability research on Skydive for macOS. The goal is to understand how a real Skydive session might drive a simulator with different observations and controls. This repository contains evidence and design notes. It has no affiliation with OpenAI.

**Current result.** The desktop build includes a connection log, a typed event model and a JSON validation path. No verified sample connects the log's displayed bytes to the original WebRTC application message. No third-party Skydive client has been demonstrated.

| Question | Research |
| --- | --- |
| What can the connection log actually show? | [Controller, data flow and serialization evidence](docs/connection-log.md) |
| What did the earlier network capture establish? | [Observations and limitations](docs/observations.md) |
| What would prove client compatibility? | [Validation plan](docs/validation.md) |

## Evidence rules

- **Observed** means a sanitized result from an earlier local capture. **Static** means a declaration or literal present in a specific build. **Documented** means a published specification or product statement. **Inferred** identifies an interpretation that still needs a test.
- Results are build-specific. Record the app version, evidence source, competing explanations and validation status for each change. Correct the existing claim when evidence changes.
- Keep all user data, product binaries, transcripts, credentials, raw logs, recordings and packet captures outside this repository. Use invented examples for tests.
- Use pull requests. No deployment, live traffic, or credentials are required to review this work.

## Research log

**2026-12-14** · Established a baseline for build 26.1213.1002518. Identified the distinction between the app's log presentation, the transceiver's event bytes and its decoded command objects. Corrected the app event count from 18 to 17.
