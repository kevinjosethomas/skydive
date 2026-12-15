import AppKit
import SkydiveKit

if CommandLine.arguments.dropFirst().first == "decode" {
  while let line = readLine() {
    do {
      let batch = try CommandBatch.parse(Data(line.utf8))
      let summary = batch.updates.map {
        [
          "operation": $0.op.rawValue,
          "kind": $0.rejectedCommand ? "rejected" : $0.command?.type ?? "none",
        ]
      }
      let data = try JSONSerialization.data(
        withJSONObject: ["sequence": String(batch.sequence), "updates": summary],
        options: [.sortedKeys])
      print(String(decoding: data, as: UTF8.self))
    } catch {
      print(#"{"error":"invalid_batch"}"#)
    }
    fflush(stdout)
  }
} else if CommandLine.arguments.dropFirst().first == "desktop" {
  runDesktop()
} else {
  print("Usage: skydive-client desktop | decode")
}
