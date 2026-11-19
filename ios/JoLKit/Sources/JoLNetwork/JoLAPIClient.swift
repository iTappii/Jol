import Foundation
import JoLDomain
import OpenAPIRuntime
import OpenAPIURLSession

/// Thin facade over the client generated from `openapi.json` (no hand-written DTOs).
/// It maps generated `Components.Schemas.*` types to `JoLDomain` models so screens never
/// depend on the wire format.
public struct JoLAPIClient: Sendable {
    let client: Client
    public let baseURL: URL

    /// `authorizer` supplies the `Authorization` header per operation (nil = anonymous client).
    public init(baseURL: URL, session: URLSession = .shared, authorizer: (any RequestAuthorizer)? = nil) {
        self.baseURL = baseURL
        self.client = Client(
            serverURL: baseURL,
            transport: URLSessionTransport(configuration: .init(session: session)),
            middlewares: authorizer.map { [AuthorizationMiddleware(authorizer: $0)] } ?? []
        )
    }

    public func health() async throws -> ServerStatus {
        let output = try await client.getHealth()
        switch output {
        case .ok(let ok):
            let body = try ok.body.json
            return ServerStatus(status: body.status, version: body.version, environment: body.environment)
        case .undocumented(let statusCode, _):
            throw APIError.unexpectedStatus(statusCode)
        }
    }
}

public enum APIError: Error, Equatable, LocalizedError {
    case unexpectedStatus(Int)
    case notFound
    /// 401: no or expired credentials.
    case unauthorized
    /// 409: e.g. the e-mail belongs to a staff account.
    case conflict
    /// 429.
    case rateLimited
    case invalidResponse

    public var errorDescription: String? {
        switch self {
        case .unexpectedStatus(let code): "Server answered \(code)"
        case .notFound: "Not found"
        case .unauthorized: "Not signed in"
        case .conflict: "Conflict"
        case .rateLimited: "Too many requests"
        case .invalidResponse: "Unexpected response"
        }
    }
}
