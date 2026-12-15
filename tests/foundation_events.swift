// Synthetic comparison only. No installed app code or session data.
import Foundation

let inputID = "00000000-0000-4000-8000-000000000001"
let resultID = "00000000-0000-4000-8000-000000000002"
let input: [String: Any] = ["type": "input.text.append", "event_id": inputID,
                             "text": "雪 / 🧭\n\t\"test\"\\end", "source": "typed",
                             "submission_id": "sample"]
let timestamps: [Double] = [12.375, 0, -0.0, 1, 0.1, 0.2, 1.1, 464.234, 3.14,
                            1765748123456.125, 1765748123.456, 0.000001, 0.000002,
                            0.000003, 0.333333, 0.000012, 0.000123456789, 1e16, 1e19]
let results: [[String: Any]] = timestamps.map { timestamp in
    ["type": "computer.command.results", "event_id": resultID,
     "results": [["command_id": "step", "status": "succeeded",
                  "timestamp": timestamp] as [String: Any]]]
}
for object in [input] + results {
    let data = try JSONSerialization.data(withJSONObject: object, options: [])
    print(String(decoding: data, as: UTF8.self))
}
