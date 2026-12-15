# WebRTC media negotiation

The installed Python wheel and a standalone native WebRTC peer accepted each other's session descriptions in an offer and answer exchange. The native answer retained Opus, H.264 with retransmission and a data section. No Skydive service participated. The native peer used a public framework whose version may differ from the desktop build.

## Evidence for the profile

**Static** · Desktop build 26.1213.1002518, executable SHA-256 `c6dfa0abf5501b8c53484a120be7c5f487249180c50e381c9316dc7205dcf172`. One peer construction path sets SDP semantics to 1 and bundle policy to 2. A shared transceiver initializer receives direction 0 and one stream ID, `skydive`. The audio track ID is `audio` and the video track ID is `screen`. The audio transceiver is added first. Sender capability filtering uses the names Opus for audio and H264 and RTX for video. The path checks H.264 availability and applies preferences on the transceivers. The [channel configuration](headless.md#desktop-evidence) is separate.

**Documented** · The WebRTC [configuration](https://webrtc.googlesource.com/src/+/refs/heads/main/sdk/objc/api/peerconnection/RTCConfiguration.h) and [transceiver](https://webrtc.googlesource.com/src/+/refs/heads/main/sdk/objc/api/peerconnection/RTCRtpTransceiver.h) headers give these enum values. The [native test](../tests/native_offer.m) checks them at compile time against the downloaded framework.

**Inferred** · This path suggests Unified Plan, maximum bundling and bidirectional media with the preferences above. A different path or build may choose other settings. No original desktop SDP, negotiated codec list or actual stream was available for comparison. The [HTTP observations](observations.md) preserve the shape of signaling messages.

## SDK behavior

The default `MediaProfile.DESKTOP` offers the supplied tracks in audio then video order. It requires Opus for audio and H.264 for video, retaining RTX when available. Missing primary capabilities fail setup before signaling. The SDK sets track IDs on its wrappers. Since aiortc has no public setter for stream IDs, the SDK names the stream in the locally generated media-level MSID lines before setting the local description. It checks that each supplied track was named once. Remote descriptions pass through unchanged.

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
| H.264 profile-level-id, run A | 42001f, 42e01f | 640c32, 42e032 | 42e032 |
| H.264 profile-level-id, run B | 42001f, 42e01f | 640c34, 42e034 | 42e034 |
| Packetization mode | 1 | 1 | 1 |
| Data | SCTP port 5000 | Same | Same |

The native levels varied between local execution environments. The cause is unverified. All runs used the same public framework and both stacks accepted the descriptions. The SDK advertises its own encoder capabilities. No byte match is claimed.

Separate [local integration tests](../tests/webrtc_integration.py) use two aiortc peers. They exercise decoded audio and video, the negotiated channel, synthetic actions and incoming audio consumption. The [parity checklist](parity.md) tracks the independent application messages and authorized service session still needed.

## Reproduce on macOS

Install the wheel and test dependencies as described in [headless validation](headless.md#validation). Use Xcode command line tools and the [public LiveKit WebRTC release](https://github.com/livekit/webrtc-xcframework/releases/tag/150.7871.10). The checksum is from its [Swift package manifest](https://github.com/livekit/webrtc-xcframework/blob/150.7871.10/Package.swift). Keep the framework outside this repository.

```sh
(
  set -eu
  temp="$(mktemp -d)"
  curl -fL -o "$temp/LiveKitWebRTC.zip" https://github.com/livekit/webrtc-xcframework/releases/download/150.7871.10/LiveKitWebRTC.xcframework.zip
  echo "8a521ec9ce843b143310c92260077717d3ddb4df82c21f3d99da92c455b7dd60  $temp/LiveKitWebRTC.zip" | shasum -a 256 -c -
  unzip -q "$temp/LiveKitWebRTC.zip" 'LiveKitWebRTC.xcframework/macos-*/*' -d "$temp"
  .venv-webrtc/bin/python tests/compare_native_offer.py "$temp/LiveKitWebRTC.xcframework/macos-arm64_x86_64"
)
```

The harness compiles the standalone test in a temporary directory. It reports only codec profiles and pass status. No desktop installation, user session, camera or microphone input is required.
