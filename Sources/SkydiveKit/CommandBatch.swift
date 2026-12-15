import Foundation

/// Partial projection of the installed decoder, for offline samples only.
public struct CommandBatch: Decodable, Sendable {
  public enum Operation: String, Decodable, Sendable { case begin, delta, ready, cancelled }
  public enum Fragment: Equatable, Sendable {
    case text(String)
    case points([String])
  }
  public enum DecodeError: Error { case wrongEvent, invalidCommand, oversized }

  public struct Command: Decodable, Sendable {
    public let type: String
    public let text: String?
    public let button: String?
    public let dy: Int?
    public let name: String?
    public let ms: Double?
    public let timestamp: Double?
    public let canvasID: String?
    public let taskID: Int?
    enum CodingKeys: String, CodingKey {
      case type, text, button, dy, name, ms, timestamp
      case canvasID = "canvas_id"
      case taskID = "task_id"
    }
    public init(from decoder: Decoder) throws {
      let c = try decoder.container(keyedBy: CodingKeys.self)
      type = try c.decode(String.self, forKey: .type)
      guard Self.kinds.contains(type) else { throw DecodeError.invalidCommand }
      text = type == "computer.text" ? try c.decode(String.self, forKey: .text) : nil
      button =
        ["computer.click", "computer.drag"].contains(type)
        ? try c.decode(String.self, forKey: .button) : nil
      dy = type == "computer.scroll" ? try c.decode(Int.self, forKey: .dy) : nil
      name = type == "computer.hotkey" ? try c.decode(String.self, forKey: .name) : nil
      ms = type == "computer.sleep" ? try c.decode(Double.self, forKey: .ms) : nil
      timestamp = type == "computer.wait" ? try c.decode(Double.self, forKey: .timestamp) : nil
      canvasID = type == "computer.canvas" ? try c.decode(String.self, forKey: .canvasID) : nil
      taskID = type.hasPrefix("computer.task.") ? try c.decode(Int.self, forKey: .taskID) : nil
    }
  }

  public struct Update: Decodable, Sendable {
    public let op: Operation
    public let commandID: String
    public let captureTime: Int64?
    public let commandType: String?
    public let command: Command?
    public let rejectedCommand: Bool
    public let fragment: Fragment?
    public var beginsTyping: Bool { op == .begin && commandType == "computer.text" }
    enum CodingKeys: String, CodingKey {
      case op, command, field, append
      case commandID = "command_id"
      case captureTime = "input_video_capture_ntp_ms"
      case commandType = "command_type"
    }
    public init(from decoder: Decoder) throws {
      let c = try decoder.container(keyedBy: CodingKeys.self)
      op = try c.decode(Operation.self, forKey: .op)
      commandID = try c.decode(String.self, forKey: .commandID)
      let time = try? c.decode(Int64.self, forKey: .captureTime)
      captureTime = time.flatMap { $0 > 0 ? $0 : nil }
      commandType = try c.decodeIfPresent(String.self, forKey: .commandType)
      do {
        command = try c.decodeIfPresent(Command.self, forKey: .command)
        rejectedCommand = false
      } catch {
        command = nil
        rejectedCommand = true
      }
      switch try c.decodeIfPresent(String.self, forKey: .field) {
      case "text": fragment = try c.decodeIfPresent(String.self, forKey: .append).map(Fragment.text)
      case "points": fragment = .points(try c.decode([String].self, forKey: .append))
      default: fragment = nil
      }
    }
  }

  public let sequence: UInt64
  public let updates: [Update]
  enum CodingKeys: String, CodingKey {
    case type
    case sequence = "batch_seq"
    case updates
  }

  public init(from decoder: Decoder) throws {
    let c = try decoder.container(keyedBy: CodingKeys.self)
    guard try c.decode(String.self, forKey: .type) == "computer.commands" else {
      throw DecodeError.wrongEvent
    }
    sequence = try c.decode(UInt64.self, forKey: .sequence)
    updates = try c.decode([Update].self, forKey: .updates)
  }

  public static func parse(_ data: Data) throws -> Self {
    guard data.count <= 4_194_304 else { throw DecodeError.oversized }
    return try JSONDecoder().decode(Self.self, from: data)
  }
}
