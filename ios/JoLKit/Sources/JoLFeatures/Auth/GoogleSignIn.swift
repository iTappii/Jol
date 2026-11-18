import Foundation

/// Source of a Google ID token. The Google Sign-In SDK and its client ID are not wired yet
/// (open item for the release build); the sheet shows the Google button only when a provider is set.
public protocol GoogleIDTokenProvider: Sendable {
    @MainActor func idToken() async throws -> String
}
