// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "DraftHost",
    platforms: [.macOS(.v13)],
    products: [.library(name: "DraftHost", targets: ["DraftHost"])],
    targets: [
        .target(name: "DraftHost"),
        .testTarget(name: "DraftHostTests", dependencies: ["DraftHost"])
    ]
)
