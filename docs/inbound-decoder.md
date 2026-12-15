# Inbound command batches in the desktop decoder

**2026-12-14 · Skydive for macOS 26.1213.1002518.** The installed [build](connection-log.md) contains a decoding branch for `computer.commands`. It reads an unsigned 64-bit sequence and an array of updates. The [partial JSON Schema](../catalog/commands.schema.json) describes the expected shape of that decoded object. No WebRTC payload has been observed.

## Evidence and confidence

The earlier [key comparison](serialization.md) compared Swift names. This pass checked how compiled code selects strings for those enums. The [name catalog](../catalog/decoder-names.json) pairs 106 cases with selected strings. Twenty-five differ in spelling. Only the strings are directly determined by the selectors. A particular role on the wire needs separate evidence.

| Group | Cases | Different spellings | Example |
| --- | ---: | ---: | --- |
| Event keys | 25 | 10 | `batch` → `batch_seq` |
| Update keys | 8 | 3 | `id` → `command_id` |
| Command keys | 31 | 5 | `start` → `start_degrees` |
| Style keys | 5 | 1 | `textStyle` → `text_style` |
| Command kinds | 33 | 6 | `activate` → `task.activate` |
| Update operations | 4 | 0 | `cancelled` |

**Method.** Read the installed image as data. Align enum case order from Swift reflection with the strings produced by constant selection for each case index. Resolve both inline and referenced strings. Compare the two available selectors for update and style keys independently. They agreed for all 13 entries. Check the event and update container types against their metadata, then follow key indices to the corresponding Swift decoding calls. Distinguish a throwing read from an optional read and from an error that the caller handles. No app code ran as part of the analysis. No settings, sessions or network routes changed.

## What the branch reads

The event container first decodes `type` as a string. For the `computer.commands` comparison, key index 15 selects `batch_seq` and the corresponding call decodes UInt64. Index 5 selects `updates` and the generic decoding type resolves to an array of SkydiveAppEvent.Update. This independently agrees with the earlier reflected tuple. The integer's role in ordering, its initial value and the response to a gap remain open.

| Update key | Static evidence | Implication for an offline reader |
| --- | --- | --- |
| `op` | Required Operation, with selectors for begin, delta, ready and cancelled | Preserve all four states. The legal transitions remain unknown. |
| `command_id` | Required string | The outer event key `id` has a different spelling. |
| `input_video_capture_ntp_ms` | Int64 read with error recovery. Values below one take the absent path. | A missing timestamp can survive decoding. A zero value cannot establish a capture time. |
| `command` | Nested Command read with a recovery path | A decoded update can lack a command. |
| `command_type` | Optional string. Comparisons include `computer.text` and `computer.ink`. | Avoid guessing a uniform prefix from the local kind names. |
| `preview` | The ink path selects Ink. Another branch uses an optional Placement. | Preserve the branch context. |
| `field`, `append` | With `points`, the decoder reads an array of strings. With `text`, it reads an optional string. | Validate the value with its discriminator. Point string syntax remains unknown. |

The local typing flag is set on a begin operation with `computer.text`. It is absent from the update key selector. A reader that requires the literal property `beginsTyping` would impose an extra constraint.

Other branches in the same decoder compare `computer.label.updated` and read a string `label_id` and optional string `title`. A `tool.call` branch reads a string `call_id`. These are partial observations of individual branches. The published schema covers only the command batch.

## Nested command discriminator

**Independent static check.** Six separate arrays of static strings agree in order and spelling with every one of the 106 selector results. Both representations come from the same build. This cross-check guards against a misread selector, while only independent samples can test transport fidelity.

The nested Command decoder reads its own `type` string. It checks for the prefix `computer.`, takes the suffix and looks it up in the 33-entry command-kind switch. The kind index selects one of 23 initial branches. Some kinds share a branch, and later logic may still distinguish them. This is stronger evidence than the kind names alone. The prefix check applies specifically to `command.type`. The enclosing `command_type` is a separate optional field. The schema does not assume agreement between the two.

The schema combines the prefix and the 33 suffixes and projects the following typed reads. Extra fields, value constraints and subsequent processing remain open.

| Suffix after `computer.` | Key | Swift read |
| --- | --- | --- |
| move | `x`, `y` | Nested keyed containers |
| click, drag | `button` | String |
| text | `text` | String |
| scroll | `dy`, then `dx` | Int for each |
| hotkey | `name` | String |
| sleep | `ms` | Double |
| wait | `timestamp` | Double |
| canvas | `canvas_id` | String |
| task.activate, task.dismiss, task.finish | `task_id` | Int |

A common path also reads an optional string `drawing_id`. The task identifier is an integer in this branch even though `command_id` is a string in the update. The schema describes a successfully decoded nested command. The outer update may recover from a malformed command by discarding it. A schema rejection therefore does not predict rejection of a whole batch.

## Movement and scroll

The move branch calls a shared helper twice with the indices for `x` and `y`. Its nested container resolves to Command.Keys. The helper attempts an optional UInt read of `absolute` first. The absent branch reads `relative` as an Int. A failed type or range check on `absolute` follows the error path. On this build both integer types are 64 bits. The scroll path reads two signed Int values directly on the command. Neither read uses the move helper.

The following example is invented. The apparent choice of mode is independent for each axis.

```json
{"type":"computer.move","x":{"absolute":15},"y":{"relative":-7}}
```

The schema models the apparent priority of a present, valid absolute value, even if there is another key. The [Python parser](../src/skydive/coordinates.py) deliberately rejects two non-null modes on a single axis. It also requires integer tokens, where JSON Schema can accept an integral float. Numeric range checks describe the Swift reads only. Origin, units, bounds, scaling, rounding and the sign convention for scrolling still require a reference run. There is no evidence here that a move directly specifies a physical or simulated pose.

## Validation and limits

Run `python3 -m unittest discover -s tests` with `jsonschema==4.26.0` installed to include the schema tests. Without that dependency the schema tests skip. The suite checks enum alignment, numeric limits, identifier spelling and conditional append types with invented data. It cannot verify the desktop decoder at runtime.

The schema intentionally permits extra keys and leaves preview bodies and most nested command fields unconstrained. It models expected values, so it may reject malformed timestamps the app discards and accept incomplete nested values the app rejects. A valid instance conveys no authority to execute an action. No message boundaries, text or binary kind, wrapping, outbound result schema, interruption behavior, authentication mechanism or service compatibility follow from this analysis. [Parity checks](parity.md) still need independent reference messages.
