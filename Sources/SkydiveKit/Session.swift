import Foundation

public struct Choice: Codable, Equatable, Sendable {
  public let id: String
  public let label: String
  public init(id: String, label: String) {
    self.id = id
    self.label = label
  }
}

public struct Observation: Codable, Sendable {
  public let prompt: String
  public let sensors: [String: Double]
  public let image: Data?
  public let choices: [Choice]

  public init(
    prompt: String, sensors: [String: Double] = [:], image: Data? = nil, choices: [Choice]
  ) {
    self.prompt = prompt
    self.sensors = sensors
    self.image = image
    self.choices = choices
  }

  public func validate() throws {
    func safe(_ value: String, _ max: Int) -> Bool {
      !value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && value.utf8.count <= max
        && !value.unicodeScalars.contains { CharacterSet.controlCharacters.contains($0) }
    }
    guard safe(prompt, 300), (1...6).contains(choices.count),
      Set(choices.map(\.id)).count == choices.count,
      Set(choices.map { $0.label.lowercased() }).count == choices.count,
      choices.allSatisfy({ safe($0.id, 64) && safe($0.label, 24) }),
      sensors.count <= 8, sensors.allSatisfy({ safe($0.key, 24) && $0.value.isFinite }),
      (image?.count ?? 0) <= 4_194_304
    else { throw SessionError.invalidObservation }
  }
}

public enum SessionError: String, Error, Sendable {
  case busy, closed, stale, invalidObservation, invalidChoice, invalidImage, invalidRequest
}

/// Only one decision can be outstanding. A click belongs to the view that created it.
public struct Session: Sendable {
  public private(set) var active: Int?
  public private(set) var isClosed = false
  private var allowed = Set<String>()
  private var last = 0

  public init() {}
  public mutating func present(_ observation: Observation, turn: Int) throws {
    guard !isClosed else { throw SessionError.closed }
    guard active == nil else { throw SessionError.busy }
    guard turn > last else { throw SessionError.stale }
    try observation.validate()
    allowed = Set(observation.choices.map(\.id))
    last = turn
    active = turn
  }

  public mutating func resolve(turn: Int, choice: String?) throws {
    guard !isClosed else { throw SessionError.closed }
    guard active == turn else { throw SessionError.stale }
    if let choice, !allowed.contains(choice) { throw SessionError.invalidChoice }
    active = nil
    allowed.removeAll()
  }

  public mutating func close() {
    active = nil
    allowed.removeAll()
    isClosed = true
  }
}
