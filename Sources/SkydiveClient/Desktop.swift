import AppKit
import ImageIO
import SkydiveKit

private struct Request: Decodable {
  let op: String
  let turn: Int?
  let observation: Observation?
}

@MainActor
private final class ChoiceButton: NSButton {
  var turn = 0
  var choice: String?
}

@MainActor
private final class Canvas: NSObject, NSApplicationDelegate, NSWindowDelegate {
  private let window = NSWindow(
    contentRect: NSRect(x: 0, y: 0, width: 880, height: 636),
    styleMask: [.titled, .closable, .miniaturizable],
    backing: .buffered, defer: false)
  private var session = Session()
  private var shownAt = 0.0

  func applicationDidFinishLaunching(_ notification: Notification) {
    window.title = "Skydive Canvas"
    window.isReleasedWhenClosed = false
    window.delegate = self
    window.center()
    window.appearance = NSAppearance(named: .darkAqua)
    window.backgroundColor = NSColor(srgbRed: 0.055, green: 0.081, blue: 0.13, alpha: 1)
    send(["event": "ready", "version": 1])
    DispatchQueue.global(qos: .userInitiated).async { [weak self] in
      while let line = readLine() {
        DispatchQueue.main.sync { self?.receive(line) }
      }
      DispatchQueue.main.async { NSApp.terminate(nil) }
    }
  }

  private func send(_ object: [String: Any]) {
    guard var bytes = try? JSONSerialization.data(withJSONObject: object) else { return }
    bytes.append(10)
    do { try FileHandle.standardOutput.write(contentsOf: bytes) } catch { NSApp.terminate(nil) }
  }

  private func receive(_ line: String) {
    do {
      guard line.utf8.count <= 6_000_000 else { throw SessionError.invalidRequest }
      let r = try JSONDecoder().decode(Request.self, from: Data(line.utf8))
      if r.op == "close" {
        NSApp.terminate(nil)
        return
      }
      guard let turn = r.turn else { throw SessionError.invalidRequest }
      switch r.op {
      case "present":
        guard let frame = r.observation else { throw SessionError.invalidRequest }
        try frame.validate()
        let image = try frame.image.map(thumbnail)
        try session.present(frame, turn: turn)
        render(frame, turn: turn, image: image)
        shownAt = ProcessInfo.processInfo.systemUptime
        send(["event": "shown", "turn": turn])
      case "cancel":
        try resolve(turn, choice: nil)
      default: throw SessionError.invalidRequest
      }
    } catch {
      send(["event": "error", "code": (error as? SessionError)?.rawValue ?? "invalidRequest"])
    }
  }

  private func thumbnail(_ bytes: Data) throws -> NSImage {
    guard let source = CGImageSourceCreateWithData(bytes as CFData, nil),
      let type = CGImageSourceGetType(source) as String?,
      ["public.png", "public.jpeg"].contains(type),
      let image = CGImageSourceCreateThumbnailAtIndex(
        source, 0,
        [
          kCGImageSourceCreateThumbnailFromImageAlways: true,
          kCGImageSourceCreateThumbnailWithTransform: true,
          kCGImageSourceThumbnailMaxPixelSize: 1280,
        ] as CFDictionary)
    else { throw SessionError.invalidImage }
    return NSImage(cgImage: image, size: .zero)
  }

  private func render(_ frame: Observation, turn: Int, image: NSImage?) {
    let view = NSView(frame: NSRect(x: 0, y: 0, width: 880, height: 636))
    func label(
      _ text: String, _ rect: NSRect, size: CGFloat, color: NSColor = .white,
      weight: NSFont.Weight = .medium
    ) {
      let field = NSTextField(wrappingLabelWithString: text)
      field.font = .systemFont(ofSize: size, weight: weight)
      field.frame = rect
      field.textColor = color
      view.addSubview(field)
    }
    label(
      "SIMULATION     /     TURN  \(turn)", NSRect(x: 34, y: 584, width: 650, height: 24),
      size: 14, color: .systemTeal, weight: .bold)
    label(frame.prompt, NSRect(x: 34, y: 466, width: 812, height: 110), size: 21, weight: .semibold)
    if let image {
      let panel = NSImageView(
        frame: NSRect(x: 34, y: 196, width: frame.sensors.isEmpty ? 812 : 510, height: 265))
      panel.imageScaling = .scaleProportionallyUpOrDown
      panel.image = image
      panel.setAccessibilityLabel("Observation")
      view.addSubview(panel)
    }
    if !frame.sensors.isEmpty {
      let origin: CGFloat = image == nil ? 34 : 562
      for (index, key) in frame.sensors.keys.sorted().enumerated() {
        let value = frame.sensors[key]!
        let row = CGRect(x: origin, y: 426 - 31 * CGFloat(index), width: 848 - origin, height: 28)
        let text = NSTextField(labelWithString: key + "    " + String(value))
        let size = min(17, (row.width - 6) / (0.62 * CGFloat(text.stringValue.count)))
        text.font = .monospacedSystemFont(ofSize: max(10, size), weight: .medium)
        text.textColor = .systemTeal
        text.cell?.lineBreakMode = .byTruncatingMiddle
        text.frame = row
        text.cell?.usesSingleLineMode = true
        view.addSubview(text)
      }
    }
    label(
      "Choose one action", NSRect(x: 34, y: 149, width: 600, height: 24), size: 16,
      color: .lightGray)
    let columns = frame.choices.count == 4 ? 2 : min(3, frame.choices.count)
    let width = (812 - CGFloat(columns - 1) * 12) / CGFloat(columns)
    for (i, option) in frame.choices.enumerated() {
      let button = ChoiceButton(
        frame: NSRect(
          x: 34 + CGFloat(i % columns) * (width + 12),
          y: 91 - CGFloat(i / columns) * 60, width: width, height: 49))
      button.title = option.label
      button.choice = option.id
      button.turn = turn
      button.font = .systemFont(ofSize: 17, weight: .semibold)
      button.bezelStyle = .flexiblePush
      button.target = self
      button.action = #selector(clicked(_:))
      view.addSubview(button)
    }
    let cancel = ChoiceButton(frame: NSRect(x: 744, y: 580, width: 104, height: 32))
    cancel.title = "Cancel"
    cancel.bezelStyle = .push
    cancel.turn = turn
    cancel.target = self
    cancel.action = #selector(clicked(_:))
    cancel.keyEquivalent = "\u{1b}"
    view.addSubview(cancel)
    window.contentView = view
    window.makeKeyAndOrderFront(nil)
    if turn == 1 { NSApp.activate() }
    window.displayIfNeeded()
  }

  @objc private func clicked(_ sender: ChoiceButton) {
    if let event = NSApp.currentEvent, event.type == .leftMouseUp, event.clickCount > 1 { return }
    try? resolve(sender.turn, choice: sender.choice)
  }

  private func resolve(_ turn: Int, choice: String?) throws {
    try session.resolve(turn: turn, choice: choice)
    let elapsed = ProcessInfo.processInfo.systemUptime - shownAt
    window.contentView = NSView(frame: NSRect(x: 0, y: 0, width: 880, height: 636))
    if let choice {
      send(["event": "choice", "turn": turn, "id": choice, "elapsed_ms": elapsed * 1000])
    } else {
      send(["event": "cancelled", "turn": turn])
    }
  }

  func windowWillClose(_ notification: Notification) {
    session.close()
    NSApp.terminate(nil)
  }
}

@MainActor
func runDesktop() {
  let app = NSApplication.shared
  let delegate = Canvas()
  app.setActivationPolicy(.regular)
  app.delegate = delegate
  withExtendedLifetime(delegate) { app.run() }
}
