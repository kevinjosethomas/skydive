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

The [check](../tools/check_app_server.py) now searches the generated text for 16 distinct markers and a positive control. Each bundle includes both aggregate and individual declarations. Counts of matching files do not measure independent implementations. The two profiles overlap. The check is bounded to this CLI version and literal spellings. It cannot exclude differently named, untyped or separately shipped interfaces.

## Sign-in and the bundled helper

**2026-12-14.** A user-facing diagnostic in the [pinned Skydive build](connection-log.md) says that ChatGPT sign-in needs a Codex helper from Codex or ChatGPT. The binary also contains the public method names `account/login/start` and `account/login/completed`. This supports a helper-mediated login path. Static strings cannot establish which process signed in, what rights it received or whether every launch uses the same path.

ChatGPT on the test Mac includes a newer CLI than the shell default. The following checks ran offline in an isolated Codex home. To reproduce the bundled check, repeat the commands above with the app's bundled Codex CLI in place of the shell default. Use separate output directories. Neither profile requires login to generate schemas.

| CLI | Profile | Files | Thread realtime requests | Login start and completion declared | Skydive marker matches |
| --- | --- | ---: | ---: | --- | ---: |
| 0.163.0 | Default | 318 | 0 | Yes | 0 |
| 0.163.0 | Experimental | 452 | 6 | Yes | 0 |
| 0.178.0-alpha.5 bundled | Default | 333 | 0 | Yes | 0 |
| 0.178.0-alpha.5 bundled | Experimental | 499 | 7 | Yes | 0 |

The checker verifies the login method enums and ChatGPT login variant separately. All four profiles declare the same completion fields, `loginId`, `success`, `error` and `onboardingEntrypoint`. None describes a Skydive grant or returns a WebRTC answer in the login notification. The extra experimental realtime request in the bundled version is `thread/realtime/list`. The WebRTC start transport still lists only `type` and `sdp`. No selected Skydive marker matched, including the two new receipt checks for `input.accepted` and `inference_transport`. These checks concern explicit declarations only.

**Capture limits.** The per-app proxy targeted Skydive. At the [22:52:21 cutoff](observations.md#current-capture-file-through-225221), zero of 89 request paths matched its login filter. The collector omits query strings, authorization headers, cookie values and bodies on recognized login paths. That leaves any sign-in by a separate helper or browser outside the evidence. No desktop credential was collected or used for this comparison.

**Python impact.** The [Codex authentication guide](https://learn.chatgpt.com/docs/auth?surface=cli) describes browser sign-in for Codex. The [third-party app-server guide](https://developers.openai.com/siwc/token-sharing-open-source/codex-app-server) routes eligible ChatGPT plan requests through the Responses API. [Identity scopes](https://developers.openai.com/siwc/quickstart) establish account identity. None of those sources supplies the independent Skydive authorization or offer exchange required by the SDK's Signaler. No login was launched and the Python client made no backend call.

## A misleading near match

A substring search for the observed HTTP path also finds **thread/realtime/sdp** in three files per profile. The last letter matters. The latter is an app-server notification containing threadId and sdp. The observed HTTP negotiation was a different exchange with a session and transport. The regression test distinguishes these names.

The experimental thread requests start and stop conversations, append audio, speech or text, and list voices. Start requires threadId and outputModality. The transport alternatives are WebSocket, WebRTC and an existing call. The WebRTC variant declares type and sdp. The generated itemAdded notification leaves item unconstrained with JSON Schema true. None of these declarations specifies the desktop command batch representation or an export from the Connection Log.

## Implication for parity

An SDP field or a thread event is insufficient evidence that a client can consume desktop control actions. Keep the generated schemas separate from reference samples. A useful next input would identify the desktop event protocol version, documented client authorization, and framing in both directions. Do not treat a thread realtime notification as a substitute data channel sample.
