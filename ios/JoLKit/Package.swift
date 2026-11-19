// swift-tools-version: 6.0
// JoLKit: all app code except the thin app target. One module per layer (SSOT §13):
//   JoLDomain   — models and pure logic, no dependencies
//   JoLUI       — design tokens and base components (JoL_design_v1)
//   JoLNetwork  — Swift client generated from openapi.json at build time
//   JoLStorage  — SwiftData cache and local profile
//   JoLMap      — MapLibre map, offline pack
//   JoLFeatures — screens and view models
import PackageDescription

let package = Package(
    name: "JoLKit",
    defaultLocalization: "en",
    platforms: [.iOS(.v17)],
    products: [
        .library(name: "JoLDomain", targets: ["JoLDomain"]),
        .library(name: "JoLUI", targets: ["JoLUI"]),
        .library(name: "JoLNetwork", targets: ["JoLNetwork"]),
        .library(name: "JoLStorage", targets: ["JoLStorage"]),
        .library(name: "JoLMap", targets: ["JoLMap"]),
        .library(name: "JoLFeatures", targets: ["JoLFeatures"]),
    ],
    dependencies: [
        .package(url: "https://github.com/apple/swift-openapi-generator", from: "1.6.0"),
        .package(url: "https://github.com/apple/swift-openapi-runtime", from: "1.7.0"),
        .package(url: "https://github.com/apple/swift-openapi-urlsession", from: "1.0.2"),
        .package(url: "https://github.com/apple/swift-http-types", from: "1.3.0"),
        .package(url: "https://github.com/maplibre/maplibre-gl-native-distribution", from: "6.8.0"),
    ],
    targets: [
        .target(name: "JoLDomain"),
        .target(
            name: "JoLUI",
            dependencies: ["JoLDomain"],
            resources: [.process("Resources")]
        ),
        .target(
            name: "JoLNetwork",
            dependencies: [
                "JoLDomain",
                .product(name: "OpenAPIRuntime", package: "swift-openapi-runtime"),
                .product(name: "OpenAPIURLSession", package: "swift-openapi-urlsession"),
                .product(name: "HTTPTypes", package: "swift-http-types"),
            ],
            plugins: [.plugin(name: "OpenAPIGenerator", package: "swift-openapi-generator")]
        ),
        .target(name: "JoLStorage", dependencies: ["JoLDomain"]),
        .target(
            name: "JoLMap",
            dependencies: [
                "JoLDomain",
                "JoLUI",
                .product(name: "MapLibre", package: "maplibre-gl-native-distribution"),
            ]
        ),
        .target(
            name: "JoLFeatures",
            dependencies: ["JoLDomain", "JoLUI", "JoLNetwork", "JoLStorage", "JoLMap"],
            resources: [.process("Resources")]
        ),
        .testTarget(name: "JoLDomainTests", dependencies: ["JoLDomain"]),
        .testTarget(name: "JoLFeaturesTests", dependencies: ["JoLFeatures", "JoLDomain"]),
        .testTarget(name: "JoLNetworkTests", dependencies: ["JoLNetwork", "JoLDomain"]),
    ],
    swiftLanguageModes: [.v6]
)
