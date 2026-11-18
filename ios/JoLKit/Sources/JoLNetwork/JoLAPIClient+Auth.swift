import Foundation
import JoLDomain

// Phase 2: sign-in (Apple, Google, e-mail code), refresh, logout, account deletion.

extension JoLAPIClient {
    /// `nonce` is the raw value; the app sends its SHA-256 to Apple, the server checks the hash.
    public func signInWithApple(identityToken: String, nonce: String, language: AppLanguage) async throws -> AuthSession {
        let body = try WireBridge.request(Components.Schemas.AppleSignIn.self, [
            "identity_token": identityToken, "nonce": nonce, "language": language.rawValue,
        ])
        switch try await client.signInWithApple(body: .json(body)) {
        case .ok(let ok):
            return try WireBridge.decode(WireSession.self, from: try ok.body.json).domain
        case .unauthorized:
            throw APIError.unauthorized
        case .conflict:
            throw APIError.conflict
        case .tooManyRequests:
            throw APIError.rateLimited
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    public func signInWithGoogle(idToken: String, language: AppLanguage) async throws -> AuthSession {
        let body = try WireBridge.request(Components.Schemas.GoogleSignIn.self, [
            "id_token": idToken, "language": language.rawValue,
        ])
        switch try await client.signInWithGoogle(body: .json(body)) {
        case .ok(let ok):
            return try WireBridge.decode(WireSession.self, from: try ok.body.json).domain
        case .unauthorized:
            throw APIError.unauthorized
        case .conflict:
            throw APIError.conflict
        case .tooManyRequests:
            throw APIError.rateLimited
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    public func startEmailSignIn(email: String, language: AppLanguage) async throws {
        let body = try WireBridge.request(Components.Schemas.EmailStart.self, [
            "email": email, "language": language.rawValue,
        ])
        switch try await client.startEmailSignIn(body: .json(body)) {
        case .noContent:
            return
        case .unauthorized:
            throw APIError.unauthorized
        case .conflict:
            throw APIError.conflict
        case .tooManyRequests:
            throw APIError.rateLimited
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    public func verifyEmailSignIn(email: String, code: String, language: AppLanguage) async throws -> AuthSession {
        let body = try WireBridge.request(Components.Schemas.EmailVerify.self, [
            "email": email, "code": code, "language": language.rawValue,
        ])
        switch try await client.verifyEmailSignIn(body: .json(body)) {
        case .ok(let ok):
            return try WireBridge.decode(WireSession.self, from: try ok.body.json).domain
        case .unauthorized:
            throw APIError.unauthorized
        case .conflict:
            throw APIError.conflict
        case .tooManyRequests:
            throw APIError.rateLimited
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    /// Rotates the refresh token; the old one stops working.
    public func refreshSession(refreshToken: String) async throws -> AuthSession {
        let body = try WireBridge.request(Components.Schemas.RefreshRequest.self, ["refresh_token": refreshToken])
        switch try await client.refreshSession(body: .json(body)) {
        case .ok(let ok):
            return try WireBridge.decode(WireSession.self, from: try ok.body.json).domain
        case .unauthorized:
            throw APIError.unauthorized
        case .conflict:
            throw APIError.conflict
        case .tooManyRequests:
            throw APIError.rateLimited
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    public func logout(refreshToken: String) async throws {
        let body = try WireBridge.request(Components.Schemas.RefreshRequest.self, ["refresh_token": refreshToken])
        switch try await client.logout(body: .json(body)) {
        case .noContent:
            return
        case .unprocessableContent:
            throw APIError.unexpectedStatus(422)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }

    /// Deletes the account and everything that belongs to it (App Store requirement).
    public func deleteAccount() async throws {
        switch try await client.deleteAccount() {
        case .noContent:
            return
        case .unauthorized:
            throw APIError.unauthorized
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }
}
