import Foundation
import HTTPTypes
import OpenAPIRuntime

/// Supplies the `Authorization` header value for a request: `Bearer <access token>` for the account
/// or `Trip <claim token>` for an anonymous trip. nil = send the request without credentials.
public protocol RequestAuthorizer: Sendable {
    func authorization(operationID: String, path: String?) async -> String?
}

struct AuthorizationMiddleware: ClientMiddleware {
    let authorizer: any RequestAuthorizer

    func intercept(
        _ request: HTTPRequest,
        body: HTTPBody?,
        baseURL: URL,
        operationID: String,
        next: @Sendable (HTTPRequest, HTTPBody?, URL) async throws -> (HTTPResponse, HTTPBody?)
    ) async throws -> (HTTPResponse, HTTPBody?) {
        var request = request
        if let value = await authorizer.authorization(operationID: operationID, path: request.path) {
            request.headerFields[.authorization] = value
        }
        return try await next(request, body, baseURL)
    }
}
