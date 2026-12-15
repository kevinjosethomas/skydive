# Does the Codex app server supply the missing schema?

**Finding on 2026-12-14.** The locally installed Codex CLI 0.163.0 can generate a thread realtime API definition. It does not provide an identified Skydive event schema in either tested profile. A generated notification can contain an arbitrary JSON item. That tells us nothing about whether Skydive events are ever included.

## Reproduce locally

The [app server documentation](https://learn.chatgpt.com/docs/app-server) describes the schema generator. These commands write generated files to temporary storage and use an isolated Codex home. No login or server connection was used for this comparison.

```sh
scratch=$(mktemp -d)
mkdir "$scratch/home"
codex --version
CODEX_HOME="$scratch/home" codex app-server generate-json-schema --out "$scratch/standard"
CODEX_HOME="$scratch/home" codex app-server generate-json-schema --experimental --out "$scratch/experimental"
python3 tools/check_app_server.py "$scratch/standard"
python3 tools/check_app_server.py "$scratch/experimental"
```

| Profile | JSON files | Thread realtime request names | Thread realtime notification names | Files matching a selected Skydive marker |
| --- | ---: | ---: | ---: | ---: |
| Default | 318 | 0 | 11 | 0 |
| Experimental | 452 | 6 | 11 | 0 |

The [check](../tools/check_app_server.py) searches the generated text for 14 distinct markers and a positive control. Each bundle includes both aggregate and individual declarations. Counts of matching files do not measure independent implementations. The two profiles overlap. The check is bounded to this CLI version and literal spellings. It cannot exclude differently named, untyped or separately shipped interfaces.

## A misleading near match

A substring search for the observed HTTP path also finds **thread/realtime/sdp** in three files per profile. The last letter matters. The latter is an app-server notification containing threadId and sdp. The observed HTTP negotiation was a different exchange with a session and transport. The regression test distinguishes these names.

The experimental thread requests start and stop conversations, append audio, speech or text, and list voices. Start requires threadId and outputModality. The transport alternatives are WebSocket, WebRTC and an existing call. The WebRTC variant declares type and sdp. The generated itemAdded notification leaves item unconstrained with JSON Schema true. None of these declarations specifies the desktop command batch representation or an export from the Connection Log.

## Implication for parity

An SDP field or a thread event is insufficient evidence that a client can consume desktop control actions. Keep the generated schemas separate from reference samples. A useful next input would identify the desktop event protocol version, documented client authorization, and framing in both directions. Do not treat a thread realtime notification as a substitute data channel sample.
