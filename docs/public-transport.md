# How much of the public API matches Skydive?

**2026-12-14 · desktop build 26.1213.1002518.** The public Live WebRTC creation example matches **all five** [filtered HTTP responses](../catalog/negotiations.json). The comparison found **zero of 15** [candidate event names](../catalog/evidence.json) in either public resource reference. That leaves the commands, results and interruption protocol unresolved.

## Session setup

| Evidence | Offer | Successful answer | Startup event |
| --- | --- | --- | --- |
| Skydive, five observations | JSON with a session object, WebRTC type, numeric `transport.dcid` and string SDP. Four samples also retained a Boolean `transport.instant_connect`. | HTTP 201 with `session.id`, `transport.sdp` and `transport.type` equal to `webrtc` | Unknown. The [compiled decoder](headless.md#desktop-evidence) recognizes `session.created`. |
| [Live session creation](https://developers.openai.com/api/reference/resources/live/methods/create), WebRTC case | JSON with session configuration and WebRTC transport | Same status and retained shape | [Live WebRTC guide](https://developers.openai.com/api/docs/guides/voice-webrtc?api=live) specifies `session.started`. |
| [Realtime call creation](https://developers.openai.com/api/reference/resources/realtime/subresources/calls/methods/create) | Multipart form or SDP | HTTP 201 with SDP directly | The [Realtime reference](https://developers.openai.com/api/reference/resources/realtime) includes `session.created`. |

**Documented.** OpenAI's [WebRTC optimization guide](https://developers.openai.com/api/docs/guides/realtime-webrtc-warp) describes `dcid` as the ID of a pre-negotiated data channel. Live places the field in the transport object. Realtime places it in the query. Channel negotiation can be used independently of the other WARP optimizations. [Realtime session creation](https://developers.openai.com/api/reference/resources/realtime/subresources/sessions/methods/create) issues a client token, a different operation from call creation.

**Inferred.** All five Skydive offers are consistent with a pre-negotiated data channel. The summaries preserve no ID value, channel label, ordering or reliability policy. A [later static check](headless.md#desktop-evidence) found a negotiated channel with ID 0 and an empty label, plus the same ID in a transport dictionary. They do not establish WARP usage, the meaning of `instant_connect`, or which event first permits input. The answer comparison ignores object order and replaces the example's identifier and SDP with string markers. Extra keys in the original traffic could have been filtered out. It says nothing about the contents of SDP or the format of a subsequent data channel message.

## Event and field comparison

| Published Markdown | Distinct dotted type names | Matches among 15 candidates | Separate diagnostic match | Shared field names from the catalog |
| --- | ---: | ---: | --- | --- |
| [Live](https://developers.openai.com/api/reference/resources/live.md) | 43 | 0 | None | `call_id`, `client_event_id`, `event_id` |
| [Realtime](https://developers.openai.com/api/reference/resources/realtime.md) | 64 | 0 | `session.created` | `call_id`, `event_id` |

The [checker](../tools/check_public_references.py) counts unique dotted strings at the start of quoted type declarations across each resource. This includes nested types and multiple transports. It can miss unions or other Markdown layouts. A separate case-sensitive substring search found none of the 15 candidates anywhere in either file, including `computer.commands` and `computer.command.results`. Shared field names need not have the same meaning or location.

The OpenAI developer documentation endpoint index reviewed on the same date listed 263 paths under the public v1 API. No path named Skydive or matched the observed negotiation path. This check covers the published list only. Third-party Skydive access through a desktop subscription remains **unverified**.

## ChatGPT plan authorization

The [Sign in with ChatGPT quickstart](https://developers.openai.com/siwc/quickstart) distinguishes identity access from inference. For the open-source ChatGPT plan flow, the [inference guide](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference) directs clients to the public Responses API and rules out ChatGPT backend endpoints for that flow. The [preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations) also exclude native computer use. This route supplies no documented permission or signaling contract for a Skydive WebRTC offer. A separate authorized integration may exist. None was verified in this review. The SDK does not request subscription tokens.

The [public OpenID discovery document](https://auth.openai.com/.well-known/openid-configuration) listed four scopes at review time, covering identity, profile, email and offline access. There was no explicit Skydive grant. This list also omits the plan scopes described in the [registration guide](https://developers.openai.com/siwc/token-sharing-open-source/sign-in). Absence from discovery alone cannot rule out a separate integration. Discovery required no credentials and did not initiate login.

## Reproduce without a session

Save the two linked Markdown references locally and run the command below. The script reads local files only. It checks the page titles, a known type on each page and the Live 201 WebRTC example before reporting results. Hashes identify the exact downloaded files used here. Recheck results if a hash changes.

```sh
python3 tools/check_public_references.py /path/to/live.md /path/to/realtime.md
```

| Reference | SHA-256 |
| --- | --- |
| Live | `cf99c0e459b6348e74c02c1f23b79d5efd69dd184a99f76e7f4a2d3711306eca` |
| Realtime | `f326791859006ed262a68de0bdf18c7e4a6b1be79386b1200ff95023b6c90808` |

## What would resolve the mismatch?

First obtain a provider-supported Skydive test interface with independent authentication and a versioned protocol description or test peer. For a synthetic task, compare the first inbound message, one action with its result and one interrupted action against direction-labeled reference buffers. Record the channel's text or binary mode and whether a log export preserves original bytes. [Compare the buffers](parity.md) separately from [simulator effects](validation.md). An API returning the same HTTP envelope cannot establish those properties.
