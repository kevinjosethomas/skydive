# WebRTC media negotiation

The installed Python wheel and a standalone native WebRTC peer accepted each other's session descriptions in an offer and answer exchange. The native answer retained Opus, H.264 with retransmission and a data section. No Skydive service participated. The native peer used a public framework whose version may differ from the desktop build.

## Evidence for the profile

**Static** · Desktop build 26.1213.1002518, executable SHA-256 `c6dfa0abf5501b8c53484a120be7c5f487249180c50e381c9316dc7205dcf172`. One peer construction path sets SDP semantics to 1 and bundle policy to 2. A shared transceiver initializer receives direction 0 and one stream ID, `skydive`. The audio track ID is `audio` and the video track ID is `screen`. The audio transceiver is added first. Sender capability filtering uses the names Opus for audio and H264 and RTX for video. The path checks H.264 availability and applies preferences on the transceivers. The [channel configuration](headless.md#desktop-evidence) is separate.

**Documented** · The WebRTC [configuration](https://webrtc.googlesource.com/src/+/refs/heads/main/sdk/objc/api/peerconnection/RTCConfiguration.h) and [transceiver](https://webrtc.googlesource.com/src/+/refs/heads/main/sdk/objc/api/peerconnection/RTCRtpTransceiver.h) headers give these enum values. The [native test](../tests/native_offer.m) checks them at compile time against the downloaded framework.

**Inferred** · This path suggests Unified Plan, maximum bundling and bidirectional media with the preferences above. A different path or build may choose other settings. The initial [HTTP observations](observations.md) preserved message shapes. Later, three separate offer bodies and a saved answer became available for offline comparison.

## Saved desktop offers and answer

**Observed, 2026-12-14.** Three user-supplied desktop negotiation requests contain a numeric channel ID of zero. A prose summary described a string. Parsing the JSON establishes the numeric type in all three samples. Two requests have a true instant-connect flag and one omits it. The two command extensions match the earlier static finding. The companion offer file matches the SDP in the third request after normalizing line endings. The standalone answer matches the saved HTTP 201 body by the same check. Those duplicate files do not add independent observations. The saved answer lacks evidence tying it uniquely to one of the requests.

The SDK's [offline comparison](../tests/compare_saved_negotiation.py) used a fresh candidate-free Python offer and a synthetic session. The exchange callback compared the transport fields against each sample and passed the stored response body to the SDK's signaling parser with status 201. The parser returned the stored session identifier and SDP unchanged. The SDP parser read all three sections. The checker never set a remote description, connected to an address in the answer or submitted a request to a server.

| Selected properties | Desktop evidence | Installed Python wheel |
| --- | --- | --- |
| Top-level transport fields apart from SDP | Integer channel zero and both flag variants | Match with corresponding flag argument |
| Streams, media IDs and BUNDLE | Audio and screen in one stream, sections 0, 1 and 2 bundled | Match |
| Offered directions | Both media tracks send and receive | Match |
| Audio and video | Opus, H.264 profile-level-id 42e01f only, matching RTX | Match after removing the extra 42001f variant |
| Data | SCTP port 5000, offered maximum message size 262144 | Match |
| Payload type numbers | Dynamic audio and video assignments | Different assignments, same RTX association |
| Opus format parameters | Minimum packet time and in-band FEC advertised | Absent |
| RTP extensions | Four audio and eleven video in the standalone offer | Two each |
| Feedback | Includes transport-wide feedback | Smaller set |

The saved answer advertises ICE-lite, bidirectional audio and receive-only video from the server's perspective. It includes Opus, H.264 42e01f and RTX. The actual stream, receipt order, session announcement and action messages remain unobserved. A matching answer parser cannot establish that the service will accept a fresh offer. No codec capability was added by rewriting an unsupported SDP declaration.

To repeat locally with authorized files, install the wheel and run the command below. The checker accepts JSON bodies, prints only category names and returns 1 on any selected difference. All three comparisons reported `payload_numbers`, `opus_parameters`, `extensions` and `feedback`. A zero exit status would cover only the selected properties. Authentication, session contents, candidates, byte order and full SDP equality remain outside this check.

```sh
.venv-webrtc/bin/python tests/compare_saved_negotiation.py /private/path/answer.json /private/path/offer-*.json
```

## SDK behavior

The default `MediaProfile.DESKTOP` offers the supplied tracks in audio then video order. It requires Opus for audio and H.264 profile-level-id 42e01f with packetization mode 1 and level asymmetry for video, retaining RTX when available. Missing primary capabilities fail setup before signaling. The SDK sets track IDs on its wrappers. Since aiortc has no public setter for stream IDs, the SDK names the stream in the locally generated media-level MSID lines before setting the local description. It checks that each supplied track was named once. Remote descriptions pass through unchanged.

A caller-provided RTCConfiguration takes precedence over maximum bundling. The [aiortc changelog](https://aiortc.readthedocs.io/en/latest/changelog.html) dates bundle policy configuration to 1.12. Tests count actual transports for both senders and SCTP. Shared ICE usernames alone were insufficient to distinguish one transport from three.

The SDK drains incoming media without playback. Pass `media_profile=MediaProfile.SEND_ONLY` to use general codec preferences, generated IDs and send-only transceivers. The SDK uses balanced bundling in that mode unless overridden. Neither profile captures a physical device.

## Independent local check

The [comparison](../tests/compare_native_offer.py) runs the Python client's own offer path, suppresses candidate gathering for this test, and exchanges synthetic SDP over local pipes. The native program generates a reference offer from the inferred settings. A separate native peer accepts the Python offer and creates an answer. Python installs that answer and checks that both tracks can send. The native program never installs a local description. This checks negotiation only. It does not open an ICE connection, transmit media or verify a data channel ID from SDP.

| Field | Python offer | Public native offer | Native answer to Python |
| --- | --- | --- | --- |
| Sections | Audio, video, data | Same | Same |
| BUNDLE | All three | All three | All three |
| Media direction | sendrecv | sendrecv | recvonly |
| Track identifiers | skydive audio, skydive screen | Same | No sending tracks |
| Audio | Opus | Opus | Opus |
| Video | H.264 with RTX | Same | Same |
| H.264 profile-level-id, run A | 42e01f | 640c32, 42e032 | 42e032 |
| H.264 profile-level-id, run B | 42e01f | 640c34, 42e034 | 42e034 |
| Packetization mode | 1 | 1 | 1 |
| Data | SCTP port 5000 | Same | Same |

The native levels varied between local execution environments. The cause is unverified. All runs used the same public framework and both stacks accepted the descriptions. The SDK advertises its own encoder capabilities. No byte match is claimed.

Separate [local integration tests](../tests/webrtc_integration.py) use two aiortc peers. They exercise decoded audio and video, the negotiated channel, synthetic actions and incoming audio consumption. The [parity checklist](parity.md) tracks the independent application messages and authorized service session still needed.

## Native video and action round trip

The [opt-in video test](../tests/native_video.py) connects the installed Python client to a [compiled macOS peer](../tests/native_video.m) using the same public WebRTC framework. This test opens actual local sockets. It exchanges descriptions through pipes, configures no external ICE servers, and limits the answer to UDP host candidates with addresses found in the local offer. A machine without a shared usable interface will fail this test. The native program creates no media sources, and the SDK supplies synthetic frames only. The answer is video receive-only with an SCTP data section.

1. Both peers configure negotiated, ordered channel 0 with an empty label. A synthetic session announcement matches the ID assigned during local signaling and releases the SDK's media gate.
2. Python submits typed input and streams 160 × 120 video at a target of 20 frames per second. The native H.264 receiver computes right-minus-left mean luma on decoded frames. The expected side stays in Python.
3. The peer sends a pending action as text. After delivery, the test submits an interruption request. The peer sends a matching cancellation. The SDK wakes its waiter, exposes the cancellation and rejects a stale success result.
4. The native peer sends the direction in a binary JSON message. The SDK maps its text command to a local enum and returns a result. The native delegate checks the outbound message kind, command ID and status before reporting contrast.

| Bright side | Native luma difference | Python action | Cancelled result | Replacement result |
| --- | ---: | --- | --- | --- |
| Right | +219 | right | Rejected | Verified |
| Left | −219 | left | Rejected | Verified |

The measured luma difference is specific to these runs. The test requires the correct sign and a magnitude above 100. No device input or operating system actions are involved. This test exercises interoperability with a second WebRTC implementation. Its event names, order and text versus binary choices are deliberately synthetic. Only the [separate Python loopback tests](headless.md#validation) have verified audio delivery. Neither fixture establishes the actual Skydive message format, action space or service access.

## Reproduce on macOS

Install the wheel and test dependencies as described in [headless validation](headless.md#validation). Use Xcode command line tools and the [public LiveKit WebRTC release](https://github.com/livekit/webrtc-xcframework/releases/tag/150.7871.10). The checksum is from its [Swift package manifest](https://github.com/livekit/webrtc-xcframework/blob/150.7871.10/Package.swift). Keep the framework outside this repository.

```sh
(
  set -eu
  temp="$(mktemp -d)"
  curl -fL -o "$temp/LiveKitWebRTC.zip" https://github.com/livekit/webrtc-xcframework/releases/download/150.7871.10/LiveKitWebRTC.xcframework.zip
  echo "8a521ec9ce843b143310c92260077717d3ddb4df82c21f3d99da92c455b7dd60  $temp/LiveKitWebRTC.zip" | shasum -a 256 -c -
  unzip -q "$temp/LiveKitWebRTC.zip" 'LiveKitWebRTC.xcframework/macos-*/*' -d "$temp"
  framework="$temp/LiveKitWebRTC.xcframework/macos-arm64_x86_64"
  .venv-webrtc/bin/python tests/compare_native_offer.py "$framework"
  # Optional, opens a local WebRTC connection for each scene
  .venv-webrtc/bin/python tests/native_video.py "$framework"
)
```

Each harness compiles its own test in a temporary directory. The reports contain codec profiles, synthetic contrast, decisions and pass status. No desktop installation, user session, camera or microphone input is required.
