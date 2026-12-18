# Skydive API reference

[README](../README.md) · [Python client](#python-client) · [HTTP](#http-endpoints) · [WebRTC](#webrtc) · [Events](#events) · [Commands](#commands) · [Action schemas](#action-schemas) · [Other HTTP schemas](#other-http-schemas)

This independent reference describes the Python wrapper, filtered desktop HTTP observations from December 2026 and names recovered from desktop build `26.1213.1002518`. It does not establish a supported public API or production compatibility. TypeScript describes JSON shapes.

## Python client

With an existing Skydive token, run `uv run openai-skydive login --token` to save it as `openai-skydive/token` under your user config directory (`~/.config/openai-skydive/token` on Linux, `~/Library/Application Support/openai-skydive/token` on macOS) with owner-only permissions. `SKYDIVE_TOKEN` overrides the saved token. Use `status` to check for a credential and `logout` to remove it.

Run `uv run openai-skydive login` to sign in through your browser. It uses the public OAuth client ID of the open-source Codex CLI (`app_EMoamEEZ73f0CkXaXp7hrann`) with the callback `http://127.0.0.1:1455/auth/callback`, so the consent screen names Codex. This package is unofficial; it receives the access token on your machine and saves it without automatic refresh. Only a successful session confirms Skydive access.

The built-in `signaler()` sends the token only to `https://chatgpt.com/realtime/sd`. When no token is saved, the first session request opens the browser sign-in and saves the token before it continues. Set `SKYDIVE_ACCOUNT_ID` if you need to select a workspace. To supply your own connection function, pass `--signal module:callable`. This overrides the built-in sign-in path.

### Typed session

Supply an async stream of PyAV video frames. This example prints proposed actions without executing them.

```python
from skydive import SkydiveSession, VideoInput, computer_actions, signaler

async def observe(frames):
    async with SkydiveSession(
        signaler(),
        computer_actions(),
        video=VideoInput(frames, fps=20),
        instruction="Click the red square.",
    ) as session:
        async for event in session.events():
            if event.action is not None:
                print(event.action.kind)
                session.send_result(event.update.command_id, "failed", code="invalid_command")
```

### Configuration

Choose either text or voice.

| Parameter | What you provide |
| --- | --- |
| `signal` | An async function that authenticates the [session request](#post-realtimesd) and returns the WebRTC answer. |
| `video` | The frames Skydive sees, such as a game board or a robot’s camera feed. |
| `action_space` | Use `computer_actions()` for standard commands or `ActionSpace` to map them to local controls. |
| `instruction` or `audio` | A text prompt like `"Open the drawer."` or a voice stream via `AudioInput(pcm_chunks)`. |

For example, tell Skydive that **Q raises the gripper**. When it sends a `computer.press` command for Q, your Python code moves the simulated arm.

<details>
<summary>Optional connection settings</summary>

| Parameter | What it controls | Default |
| --- | --- | --- |
| `configuration` | WebRTC network settings, such as which ICE servers to use. | No ICE servers |
| `queue_limit` | How many incoming updates can wait for your code to process them. | 128 |
| `timeout` | How long to wait for connection setup or an input acknowledgement. | 15 seconds |

</details>

## HTTP endpoints

All six routes below appeared in filtered HTTPS traffic. Only the first negotiated a session. There is no evidence that the other five are prerequisites for streaming.

| Method | Host and path                         | Observed success | Purpose                     |
| ------ | ------------------------------------- | ---------------- | --------------------------- |
| POST   | `chatgpt.com/realtime/sd`             | 201              | Session negotiation         |
| GET    | `chatgpt.com/backend-api/tbo/primary` | 200              | Profile and selection       |
| GET    | `chatgpt.com/backend-api/wham/usage`  | 200              | Usage, credits and limits   |
| POST   | `chatgpt.com/ces/v1/rgstr`            | 202              | Likely analytics            |
| POST   | `ab.chatgpt.com/v1/initialize`        | 200              | Feature configuration       |
| HEAD   | `chatgpt.com/robots.txt`              | 200              | Possible connectivity check |

### POST /realtime/sd

[SessionSignaler](../src/skydive/signaling.py) serializes an SDP offer and the caller's session object as UTF-8 JSON. Its async exchange takes bytes and returns an HTTP status and response bytes. The adapter supplies the trusted destination, authentication and HTTP transport. Keep credentials out of the session object.

The request and successful response have these shapes. `dcid` names the negotiated data channel. The client permits IDs from 0 through 65534. Samples exist with and without `instant_connect`.

```ts
export type Offer = {
  session: DesktopSession
  transport: { type: "webrtc"; sdp: string; dcid?: number; instant_connect?: boolean }
}
export type Answer201 = { session: { id: string }; transport: { type: "webrtc"; sdp: string } }
```

The client requires HTTP 201, a nonblank session ID and a WebRTC answer with nonblank SDP. It caps each signaling body at 1 MiB and raises `SignalingError` for other HTTP statuses without exposing response bodies. The HTTP response contains no command array.

### Desktop session fields

This sample combines fields seen across desktop requests. The signaler passes through the supplied configuration. It cannot confirm support for arbitrary native actions.

```ts
export interface DesktopSession {
  type: "skydive"
  context?: string
  dot_id?: string
  input?: unknown[]
  frame_telemetry?: boolean
  history?: {
    id: string
    number: number
    remaining_items: number
    resume: boolean
    retention_days: number
  }
  computer?: {
    platform: string
    reasoning_effort: string
    inspect: boolean
    keyboard: { keys: string[]; symbolic_hotkeys: string[] }
    command_extensions: string[]
    previews: string[]
    drawing: { supported: string[] }
    timing: { client_action_freshness: boolean; sleep_mode: string; client_monotonic: boolean }
  }
  state_snapshot?: {
    version: number
    revision: number
    next_task_id: number
    last_update_id: string
    tasks: Array<{
      id: number
      title: string
      request: string
      state: string
      source: string
      hidden: boolean
      created: number
      changed: number
      last_accessed: number
      activated?: number
      deactivated?: number
      reason?: string
    }>
    files: Array<{
      id: string
      owner_task_id: number
      revision: number
      ciphertext: string
      referenced_task_ids: number[]
      referenced_item_ids?: string[]
    }>
    deferred_tasks: {
      visible_count: number
      ids: number[]
      submission_ids: string[]
      wire_bytes: number
    }
    deferred_files: Array<{ task_id: number; wire_bytes: number; count: number }>
  }
}
```

One macOS sample advertised `reasoning_effort: "xhigh"`, extensions `confirm` and `hangup`, drawing support for `ink` and `annotations.clear`, preview `label_text`, inspection and relative sleep timing. History and snapshot revisions describe context that may carry across sessions. The sample does not establish how to construct a fresh account's state.

## WebRTC

| Stream       | Direction                   | Contents                                                                                |
| ------------ | --------------------------- | --------------------------------------------------------------------------------------- |
| Video        | Client → peer               | H.264 frames with STIME v3 timing metadata                                              |
| Audio        | Bidirectional in voice mode | Opus audio. Typed mode offers a send-only audio transceiver without a microphone track. |
| Data channel | Bidirectional               | Ordered JSON text messages, negotiated ID 0 and empty label by default                  |

1. Install the SDP answer and wait for the data channel to open. Match the ID in `session.created` to the HTTP response.
2. In typed mode, send the initial instruction once and wait for its matching receipt before enabling media. Voice mode enables media after session creation.
3. Stream continuously. Command batches arrive independently of frame delivery. The application validates proposed actions and reports actual outcomes. Later video frames show what changed.
4. On normal local shutdown the client attempts `session.close` and briefly drains queued messages. It does not require a final peer receipt before closing.

### How commands refer to frames

The [encoder](../src/skydive/frame_timing.py) inserts an H.264 SEI message carrying an NTP timestamp and elapsed microseconds. The client keeps the last 64 frame stamps, dimensions and presentation timestamps, about 3.2 seconds at 20 fps. It stores no pixels in this index.

A ready command uses `input_video_capture_ntp_ms` to select the exact frame stamp. It can inherit the timestamp from its preview. The client skips stale actions instead of applying them to a newer image. New instructions and interruptions invalidate earlier context.

## Events

Each inbound message to [SkydiveSession](../src/skydive/session.py) must be JSON text of at most 65,536 UTF-8 bytes. Duplicate keys and nonfinite numbers are rejected. The [decoder](../src/skydive/actions.py) handles known envelopes. The high-level session rejects unsupported events.

### Client to peer

```ts
export type ClientEvent = { event_id: string } & (
  | { type: "input.text.append"; source: "typed"; text: string; submission_id: string }
  | { type: "computer.command.results"; held_modifiers: []; results: [Result] }
  | { type: "tool.result.submit"; call_id: string; status: "failed"; output: string }
  | { type: "session.close" }
)
export type Result = { command_id: string; code?: string } & (
  { status: "succeeded"; timestamp?: number } | { status: "failed" | "skipped"; timestamp?: never }
)
// Lower-level Client can omit submission_id and held_modifiers and send this report.
// High-level SkydiveSession suppresses startup telemetry.
export type StartupReport = {
  type: "telemetry.report"
  event_id: string
  records: Array<{
    type: "startup"
    observed_at_ntp_ms: number
    data: { offer_to_data_channel_open_ms: number; data_channel_open_to_session_created_ms: number }
  }>
}
```

### Peer to client

```ts
export type PeerEvent =
  | {
      type: "session.created"
      session: {
        id: string
        state_revision?: number | null
        window_index?: number | null
        history?: unknown
      }
    }
  | {
      type: "input.accepted"
      delivery: "inference_transport"
      client_event_id: string
      submission_id?: string | null
    }
  | { type: "computer.commands"; batch_seq: number; updates: Update[] }
  | { type: "computer.safety.started"; check_id: string }
  | { type: "computer.safety.finished"; check_id: string; outcome: string } // only allowed resumes
  | { type: "computer.label.updated"; label?: string | { text: string }; text?: string }
  | { type: "tool.call"; call_id: string }
  | {
      type: "error"
      error: {
        code: string
        message: string
        type?: string | null
        client_event_id?: string | null
      }
    }
  | {
      type: "session.closed"
      reason: "client_closed" | "server_closed" | "protocol_error" | "expired"
      frame_token_totals?: unknown
    }
  | { type: "closed"; reason: "server_closed" }
  | {
      type: "memory.update" | "memory.history.request" | "telemetry.frame"
      [field: string]: unknown
    }
```

### Instructions and receipts

A typed instruction must be nonblank and at most 8,192 UTF-16 code units. Only one input can await acknowledgement at a time. A new instruction interrupts earlier work.

```json
{
  "type": "input.text.append",
  "event_id": "e1",
  "submission_id": "s1",
  "source": "typed",
  "text": "Click the red square."
}
```

```json
{
  "type": "input.accepted",
  "client_event_id": "e1",
  "submission_id": "s1",
  "delivery": "inference_transport"
}
```

The receipt confirms delivery. Its `client_event_id` refers to the sending event. If supplied, the submission ID must also match. Results have separate event IDs and cannot satisfy an instruction receipt.

### Control events

| Event                                                        | High-level behavior                                                                                                    |
| ------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------- |
| `session.created`                                            | Reject a second announcement or mismatched session ID.                                                                 |
| `computer.safety.started`                                    | Interrupt queued actions and suspend commands. Overlapping checks fail.                                                |
| `computer.safety.finished`                                   | Resume only for the matching check ID and outcome `allowed`.                                                           |
| `computer.label.updated`                                     | Read the label string, nested label text or fallback text into `client.label` when unblocked.                          |
| `tool.call`                                                  | Respond with a failed `tool.result.submit` because the wrapper declares no tools. The full argument schema is unknown. |
| `memory.update`, `memory.history.request`, `telemetry.frame` | Recognize the type and ignore the payload.                                                                             |
| `error`                                                      | Raise `RemoteError` with the peer's code, message and optional metadata.                                               |
| `session.closed`                                             | Shut down. Expiry and protocol errors fail the connection.                                                             |
| `closed`                                                     | Accept only during an active session with reason `server_closed`.                                                      |

The desktop also contains names for `memory.history.page`, `memory.attachment.request`, `memory.attachment.chunk`, `memory.attachment.unavailable`, `computer.inspect.started` and `computer.input.nack`. Their directions and payloads are unconfirmed.

## Commands

A `computer.commands` message carries up to 128 updates. The first batch sequence can be any nonnegative integer below 2⁵³. Each subsequent batch advances by one. The [command stream](../src/skydive/command_stream.py) tracks previews by command ID and rejects reused completed IDs.

```ts
// Normal accepted command flow. A ready update can inherit its frame stamp from begin.
// The decoder also permits other named commands for local custom action parsers.
export type Update = {
  command_id: string
  command_type?: string
  input_video_capture_ntp_ms?: number
} & (
  | { op: "begin"; preview?: unknown }
  | { op: "delta"; field: "text"; append: string }
  | { op: "delta"; field: "points"; append: string[] }
  | { op: "ready"; command: ComputerCommand | { type: string; [field: string]: unknown } }
  | { op: "cancelled" }
)
```

A command can arrive directly as `ready`. A streamed command starts with `begin`, receives zero or more `delta` updates and ends with `ready` or `cancelled`. Previews never trigger execution. The final payload supplies the complete command.

```json
{
  "type": "computer.commands",
  "batch_seq": 42,
  "updates": [
    {
      "op": "begin",
      "command_id": "c1",
      "command_type": "computer.text",
      "input_video_capture_ntp_ms": 3980000000123
    },
    { "op": "delta", "command_id": "c1", "field": "text", "append": "Hello " },
    { "op": "delta", "command_id": "c1", "field": "text", "append": "world" },
    {
      "op": "ready",
      "command_id": "c1",
      "command": { "type": "computer.text", "text": "Hello world" }
    }
  ]
}
```

### Action schemas

**Remapping controls.** A prompt can help the model use existing commands in a new environment. Describe the bindings in `SkydiveSession(instruction=...)` and translate the corresponding commands with `ActionSpace`. The client sends the instruction as `input.text.append` with `source: "typed"`. A separate system-prompt field is unverified. A local parser does not register a new command type with the service.

#### Built-in actions

The [proposal parsers](../src/skydive/proposals.py) recognize 13 actionable kinds. The session handles two terminal kinds separately.

```ts
export type Axis = { absolute: number; relative?: never } | { relative: number; absolute?: never }
export type ComputerCommand =
  | { type: "computer.move"; x: Axis; y: Axis }
  | { type: "computer.scroll"; dx: number; dy: number }
  | { type: "computer.click"; button: "left" | "right" }
  | { type: "computer.drag"; button: "left" }
  | { type: "computer.release"; button: "left"; key?: never }
  | { type: "computer.release"; key?: string; button?: never }
  | { type: "computer.press"; character: string; key?: never }
  | { type: "computer.press" | "computer.hold"; key: string; character?: never }
  | { type: "computer.hotkey"; name: string }
  | { type: "computer.text" | "computer.label"; text: string }
  | { type: "computer.sleep"; ms: number }
  | { type: "computer.ink"; points: string[] } // "x,y" pairs
  | { type: "computer.annotations.clear" | "computer.stop" | "computer.hangup" }
```

- Each movement axis independently accepts a nonnegative absolute integer or signed relative integer. Coordinate units are unverified. Scroll deltas are integers. Move before clicking since clicks carry no coordinates.
- Press accepts a key name or one ASCII alphanumeric character. Hotkeys use a symbolic name. A release can also omit both key and button.
- Text and labels allow up to 8,192 UTF-16 code units. Ink accepts 1 to 4,096 strings such as `"120,45"` with each point inside the referenced picture. Sleep uses nonnegative integer milliseconds in Python.
- The client acknowledges terminal commands automatically. `computer.stop` ends a typed session but leaves voice available. `computer.hangup` ends either session.

#### Additional desktop commands

These 18 additional names come from the desktop decoder. The Python client has no built-in parsers for them. Only the fields recovered so far are shown.

| Names                                                                          | Partial decoder evidence        |
| ------------------------------------------------------------------------------ | ------------------------------- |
| `wait`                                                                         | Numeric `timestamp`             |
| `inspect`                                                                      | Body unknown                    |
| `box`, `fill`, `rect`, `line`, `platter`, `circle`, `arc`, `polyline`, `angle` | Complete drawing shapes unknown |
| `canvas` | String `canvas_id` |
| `canvas.list` | Body unknown |
| `confirm`, `confirm.cancel`                                                    | Bodies unknown                  |
| `task.activate`, `task.dismiss`, `task.finish`                                 | Integer `task_id`               |

### Results

`client.events()` yields command updates. When `event.action` is present, validate it in your environment and call `client.send_result(event.update.command_id, status)` once. The wrapper does not execute OS input.

```json
{
  "type": "computer.command.results",
  "event_id": "e2",
  "held_modifiers": [],
  "results": [{ "command_id": "c1", "status": "succeeded" }]
}
```

The result references the command ID. Its receipt references the result's event ID and omits the submission ID. Only successes can carry a numeric timestamp. Stale commands receive `skipped` with `stale_context`. Unmapped commands receive `failed` with `invalid_command`. Invalid payloads for known parsers can fail the session.

## Other HTTP schemas

These filtered shapes describe ancillary desktop traffic. The Python session wrapper does not invoke these endpoints. No JSON body was recorded for the HEAD route or the GET requests.

### POST /ces/v1/rgstr

```ts
export type RegistrationRequestSample = {
  events: Array<{
    user: { custom: { app: string } }
    time: number
    metadata: Record<string, unknown>
  }>
}
export type RegistrationResponseSample = { success: boolean }
```

### GET /backend-api/tbo/primary

```ts
export interface PrimaryResponseSample {
  selection: {
    thread_id: string
    generation: string
    selected_at: string
    aeon_id: string
    available: boolean
    messaging_room_id: string
  }
  profile: {
    id: string
    display_name: string
    avatar_url: string
    avatar: unknown
    avatar_id: unknown
    avatar_type: string
    avatar_manifest: {
      pet_id: string
      snapshot: {
        schema_version: number
        asset_pointer: string
        source_content_sha256: string
        content_sha256: string
        manifest_sha256: string
        width: number
        height: number
      }
    }
    color: string
    messaging_room_id: string
    description: unknown
    activity_reports_enabled: boolean
    activity_report_parent_page_id: unknown
    status: string
    safety_flag: unknown
    safety_thread_id: unknown
    safety_turn_id: unknown
    aeon_kind: string
    last_check_in_at: string
    created_at: string
    updated_at: string
    active_root_thread_id: string
    has_acknowledged_onboarding: boolean
    cloud_browser_enabled: boolean
    browser_session_windows_enabled: boolean
    pre_provisioned: boolean
    has_user_message: boolean
    owner_account_user_id: string
    model_picker_enabled: boolean
    model_options: unknown[]
    model_preference: unknown
    voice_preference: unknown
    scope: string
    is_admin_paused: boolean
    is_paused: boolean
    messaging_room_preview: unknown
  }
}
```

### GET /backend-api/wham/usage

```ts
export interface UsageResponseSample {
  user_id: string
  account_id: string
  email: string
  plan_type: string
  show_unified_usage_in_settings: boolean
  premium_exhaustion_state_known: boolean
  rate_limit: {
    allowed: boolean
    limit_reached: boolean
    primary_window: {
      used_percent: number
      limit_window_seconds: number
      reset_after_seconds: number
      reset_at: number
    }
    secondary_window: unknown
  }
  code_review_rate_limit: unknown
  additional_rate_limits: unknown
  model_usage: Record<
    string,
    { available: boolean; available_at: unknown; credits_would_enable: boolean }
  >
  credits: {
    has_credits: boolean
    unlimited: boolean
    overage_limit_reached: boolean
    balance: string
    approx_local_messages: number[]
    approx_cloud_messages: number[]
  }
  spend_control: { reached: boolean; individual_limit: unknown }
  rate_limit_reached_type: unknown
  ambient_usage: {
    default: {
      source: { kind: unknown; heading: string }
      profile_subtext: unknown
      menu: {
        rows: Array<{
          label: string
          value: { text: unknown; tone: unknown }
          hover: { text: unknown }
        }>
        actions: unknown[]
      }
    }
  }
  promo: unknown
  rate_limit_reset_credits: { available_count: number; applicable_available_count: number }
}
```

### POST ab.chatgpt.com/v1/initialize

```ts
export interface InitializeRequestSample {
  user: {
    email: string
    locale: string
    custom: {
      supports_tc_url: string
      app: string
      skydive_bundle_id: string
      supports_model_speed: string
    }
  }
  hash: string
  full_checksum: unknown
}
export interface InitializeResponseSample {
  feature_gates: Record<string, unknown>
  dynamic_configs: Record<string, unknown>
  layer_configs: Record<string, unknown>
  param_stores: Record<string, unknown>
  time: number
  has_updates: boolean
  evaluated_keys: Record<string, unknown>
  generator: string
  hash_used: string
  company_lcut: number
  target_app_used: string
  derived_fields: {
    ip: string
    browser_version: string
    country: string
    device_model: string
    app_version: string
    browser_name: string
    os_version: string
    os_name: string
    locale: string
  }
  hashed_sdk_key_used: string
  can_record_session: boolean
  session_recording_rate: number
  recording_blocked: boolean
  session_recording_privacy_settings: { privacy_mode: string }
  sdk_flags: { enabled_log_event_compression: boolean; enable_log_event_compression: boolean }
  sdk_configs: { store_g: string; live_values_auto_refresh_interval_seconds: number }
  full_checksum: string
}
```
