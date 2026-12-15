# Skydive

Headless Python WebRTC transport and independent research into Skydive interoperability. No affiliation with OpenAI.

## Run the headless test

```sh
uv venv --python 3.13 .venv-webrtc
uv pip install --python .venv-webrtc/bin/python '.[test]'
.venv-webrtc/bin/python examples/media_roundtrip.py
```

The [Python SDK](docs/headless.md) sends audio and video from your own sources, receives data channel events and projects validated commands into typed simulator actions. No macOS application, microphone, display or desktop session is required.

**Status.** The [local test peer](examples/media_roundtrip.py) computes decisions from decoded sound and pixels. An authenticated Skydive signaling adapter is missing. These tests establish local WebRTC behavior only. No original application messages have been obtained from the service.

## Research

| Question | Research |
| --- | --- |
| What media does the SDK offer? | [Desktop profile and native WebRTC comparison](docs/media-negotiation.md) |
| How are typed inputs and command results sent? | [Outbound JSON and WebRTC framing](docs/outbound.md) |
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

**2026-12-14** · Added the [headless WebRTC SDK](docs/headless.md), compared two further negotiations and traced startup metadata and the command extension list.

**2026-12-14** · Traced [movement coordinates](docs/inbound-decoder.md#movement-and-scroll), tested cancellation after action delivery and checked [ChatGPT plan authorization](docs/public-transport.md#chatgpt-plan-authorization).

**2026-12-14** · Mapped [session closure and peer errors](docs/headless.md#session-termination) and tested shutdown during WebRTC setup and streaming.

**2026-12-14** · Traced [outbound JSON and text framing](docs/outbound.md), compared synthetic events with macOS Foundation and tested two-way messaging between local peers.

**2026-12-14** · Matched the negotiated channel ID in [two desktop construction paths](docs/headless.md#desktop-evidence) and tested the new defaults against an independently configured local peer.

**2026-12-14** · Traced the [typed input receipt](docs/outbound.md#input-receipts) and tested correlation while commands arrive independently.

**2026-12-14** · Compared [ChatGPT sign-in and realtime declarations](docs/app-server.md#sign-in-and-the-bundled-helper) across the bundled and standalone Codex CLIs.

**2026-12-14** · Added [JSON signaling and session ID checks](docs/headless.md#json-session-negotiation) with tests for authenticated local HTTPS offers and withheld media on setup failure.

**2026-12-14** · Compared [Python and native WebRTC offers](docs/media-negotiation.md) and verified negotiation with an independent public framework.

**2026-12-14** · Verified [native video decoding, interruption and action results](docs/media-negotiation.md#native-video-and-action-round-trip) with synthetic scenes and a local public WebRTC peer.

**2026-12-14** · Checked [three desktop offers and a saved answer](docs/media-negotiation.md#saved-desktop-offers-and-answer) offline. The SDK now selects the observed H.264 variant. Four comparison categories still differ.

## Check the catalog

After installing the test dependencies above, run `.venv-webrtc/bin/python -m unittest discover -s tests -v` with Python 3.11 or later. These checks validate internal consistency and compare the catalog with summarized observations. They do not test any live service or require a Skydive installation.
