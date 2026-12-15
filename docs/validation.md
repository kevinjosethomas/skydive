# What would establish compatibility?

## Next evidence, in order

1. Request a supported integration contract or a sanitized sample from the provider. Ask for versioning, message boundaries, codec, direction, correlation IDs, error behavior, media negotiation and supported action capabilities.
2. If the product exposes a supported Connection Log export, use a separate synthetic session on a blank simulator. Avoid personal content. Compare only event kinds, key names, structural types, direction and timing. A raw display label alone cannot establish byte identity.
3. On a peer we control, compare the original application buffer, the bytes submitted to the transport, and its rendered log. Use invented values and local digests. Include whitespace changes, Unicode, repeated events, omitted versus null fields, reordered keys and split or batched events. This checks the measurement method only.
4. For a claim of Skydive interoperability, require an authorized reference peer or conformance suite. Verify the same version, both directions, required fields, framing, reconnection, acknowledgements and cancellation. Keep unsupported private endpoints and desktop credentials out of tests.

## Criteria for stronger claims

| Claim | Minimum evidence |
| --- | --- |
| A field occurs in a specific message | A labeled sample with known direction and version, or a specification |
| A field is required | A normative rule or controlled conformance test covering omission |
| A displayed object retains original bytes | Same-event byte comparison with an independent reference at the application boundary |
| An update is safe to execute | A documented commit rule plus local validation and a successful simulator test |
| A custom robot action space works | An explicitly supported capability contract and a simulator-only round trip |

For an experiment using Skydive itself, a visible simulator can present synthetic observations and receive standard desktop input within its own window. Record permitted input events, simulation revisions and the first changed rendered frame. This tests behavior, with no claim of native protocol integration. Keep physical hardware disconnected.

For timing, use one monotonic clock on the test client. Separate start to ready, input to first substantive output and input to first visible state change. Report p50 and p95 with sample sizes, misses, cancellations and timeouts. Record speech onset and end separately. Correlate with [WebRTC connection statistics](https://www.w3.org/TR/webrtc-stats/) where available. None of these intervals isolates model computation.
