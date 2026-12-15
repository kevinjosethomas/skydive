// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "SkydiveClient",
    platforms: [.macOS(.v14)],
    products: [
        .library(name: "SkydiveKit", targets: ["SkydiveKit"]),
        .executable(name: "skydive-client", targets: ["SkydiveClient"])
    ],
    targets: [
        .target(name: "SkydiveKit"),
        .executableTarget(name: "SkydiveClient", dependencies: ["SkydiveKit"]),
        .testTarget(name: "SkydiveKitTests", dependencies: ["SkydiveKit"], path: "tests/SkydiveKitTests")
    ]
)
