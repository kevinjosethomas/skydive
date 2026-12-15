import Foundation
import Testing

@testable import SkydiveKit

private let choices = [Choice(id: "east", label: "Right"), Choice(id: "west", label: "Left")]
private let sample = Observation(prompt: "Select a direction.", sensors: ["x": 2], choices: choices)

@Test func sessionBoundaries() throws {
  var s = Session()
  try s.present(sample, turn: 1)
  #expect(throws: SessionError.busy) { try s.present(sample, turn: 2) }
  #expect(throws: SessionError.invalidChoice) { try s.resolve(turn: 1, choice: "up") }
  try s.resolve(turn: 1, choice: "east")
  #expect(throws: SessionError.stale) { try s.resolve(turn: 1, choice: "east") }
  #expect(throws: SessionError.stale) { try s.present(sample, turn: 1) }
  try s.present(sample, turn: 2)
  try s.resolve(turn: 2, choice: nil)
  try s.present(sample, turn: 3)
  #expect(throws: SessionError.stale) { try s.resolve(turn: 2, choice: "west") }
  #expect(s.active == 3)
  s.close()
  #expect(throws: SessionError.closed) { try s.resolve(turn: 3, choice: "west") }
  #expect(throws: SessionError.closed) { try s.present(sample, turn: 4) }
}

@Test func rejectAmbiguousInputs() {
  for o in [
    Observation(prompt: "", choices: choices),
    Observation(prompt: "x", choices: []),
    Observation(prompt: "x", choices: choices + choices),
    Observation(prompt: "x", sensors: ["temp": .nan], choices: choices),
    Observation(prompt: "x", image: Data(count: 4_194_305), choices: choices),
  ] {
    #expect(throws: SessionError.invalidObservation) { try o.validate() }
  }
}

private func batch(_ updates: String) throws -> CommandBatch {
  let raw =
    #"{"type":"computer.commands","batch_seq":18446744073709551615,"updates":[\#(updates)]}"#
  return try CommandBatch.parse(Data(raw.utf8))
}

@Test func decodeFragments() throws {
  let result = try batch(
    #"""
    {"op":"begin","command_id":"x","command_type":"computer.text"},
    {"op":"delta","command_id":"x","field":"text","append":"snow ☃"},
    {"op":"delta","command_id":"y","field":"points","append":["p"]},
    {"op":"ready","command_id":"x","command":{"type":"computer.text","text":"test"}},
    {"op":"cancelled","command_id":"y","input_video_capture_ntp_ms":-1}
    """#)
  #expect(result.sequence == UInt64.max)
  #expect(result.updates[0].beginsTyping)
  #expect(result.updates[1].fragment == .text("snow ☃"))
  #expect(result.updates[2].fragment == .points(["p"]))
  #expect(result.updates[3].command?.text == "test")
  #expect(result.updates[4].captureTime == nil)
}

@Test func malformedAndFutureCommands() throws {
  #expect(throws: DecodingError.self) { try batch(#"{"op":"ready","id":"bad"}"#) }
  #expect(throws: DecodingError.self) {
    try batch(#"{"op":"delta","command_id":"y","field":"points","append":3}"#)
  }
  for kind in ["computer.click", "computer.mystery", "click"] {
    let r = try batch(#"{"op":"ready","command_id":"x","command":{"type":"\#(kind)"}}"#)
    #expect(r.updates[0].rejectedCommand)
    #expect(r.updates[0].command == nil)
  }
}
