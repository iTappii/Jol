import AuthenticationServices
import CryptoKit
import JoLDomain
import JoLNetwork
import JoLUI
import SwiftUI

/// Sign-in sheet shown from "Save" (never at launch): Apple, Google (when configured), e-mail code.
/// On success the shown anonymous trip is attached to the account.
struct LoginSheet: View {
    @Environment(AppModel.self) private var app
    let onDone: () -> Void

    private enum EmailStage { case none, email, code }

    @State private var nonce = ""
    @State private var stage: EmailStage = .none
    @State private var email = ""
    @State private var code = ""
    @State private var isBusy = false
    @State private var errorKey: LocalizedStringKey?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: JoLSpacing.m) {
                Text("login.title", bundle: .module).font(JoLFont.screenTitle).foregroundStyle(JoLColor.text)
                Text("login.subtitle", bundle: .module).font(JoLFont.body).foregroundStyle(JoLColor.textSecondary)

                SignInWithAppleButton(.continue) { request in
                    nonce = Self.randomNonce()
                    request.requestedScopes = [.email]
                    request.nonce = Self.sha256(nonce)
                } onCompletion: { result in
                    Task { await handleApple(result) }
                }
                .signInWithAppleButtonStyle(.black)
                .frame(height: JoLSize.primaryButton)
                .clipShape(RoundedRectangle(cornerRadius: JoLRadius.button, style: .continuous))

                if app.googleProvider != nil {
                    Button { Task { await signInWithGoogle() } } label: {
                        Text("login.google", bundle: .module)
                    }
                    .buttonStyle(.jolSecondary)
                }

                emailSection

                if let errorKey {
                    Text(errorKey, bundle: .module).font(JoLFont.caption).foregroundStyle(JoLColor.accent)
                }
                Text("login.privacy", bundle: .module).font(JoLFont.caption).foregroundStyle(JoLColor.textSecondary)
            }
            .padding(JoLSpacing.edge)
        }
        .disabled(isBusy)
        .overlay { if isBusy { ProgressView().controlSize(.large) } }
        .jolScreenBackground()
        .onAppear { app.analytics.track(.screen("login_sheet")) }
    }

    @ViewBuilder
    private var emailSection: some View {
        switch stage {
        case .none:
            Button { stage = .email } label: { Text("login.email", bundle: .module) }
                .buttonStyle(.jolSecondary)
        case .email:
            VStack(alignment: .leading, spacing: JoLSpacing.s) {
                TextField(text: $email) { Text("login.email.placeholder", bundle: .module) }
                    .textContentType(.emailAddress)
                    .keyboardType(.emailAddress)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .padding(JoLSpacing.m)
                    .jolCard()
                Button { Task { await startEmail() } } label: { Text("login.email.send", bundle: .module) }
                    .buttonStyle(.jolPrimary)
                    .disabled(!email.contains("@"))
            }
        case .code:
            VStack(alignment: .leading, spacing: JoLSpacing.s) {
                Text("login.code.sent \(email)", bundle: .module).font(JoLFont.body)
                TextField(text: $code) { Text("login.code.placeholder", bundle: .module) }
                    .keyboardType(.numberPad)
                    .textContentType(.oneTimeCode)
                    .font(JoLFont.text(24, weight: .bold))
                    .padding(JoLSpacing.m)
                    .jolCard()
                Button { Task { await verifyEmail() } } label: { Text("login.code.confirm", bundle: .module) }
                    .buttonStyle(.jolPrimary)
                    .disabled(code.count < 6)
                Button { stage = .email; code = "" } label: { Text("login.code.change_email", bundle: .module) }
                    .font(JoLFont.bodyStrong)
            }
        }
    }

    // MARK: Actions

    private func handleApple(_ result: Result<ASAuthorization, Error>) async {
        switch result {
        case .failure(let error):
            // Cancelling the system sheet is not an error worth showing.
            if (error as? ASAuthorizationError)?.code != .canceled { errorKey = "login.error.apple" }
        case .success(let authorization):
            guard let credential = authorization.credential as? ASAuthorizationAppleIDCredential,
                  let tokenData = credential.identityToken,
                  let token = String(data: tokenData, encoding: .utf8) else {
                errorKey = "login.error.apple"
                return
            }
            await run(method: "apple") {
                try await app.api.signInWithApple(identityToken: token, nonce: nonce, language: app.profile.language)
            }
        }
    }

    private func signInWithGoogle() async {
        guard let provider = app.googleProvider else { return }
        await run(method: "google") {
            let idToken = try await provider.idToken()
            return try await app.api.signInWithGoogle(idToken: idToken, language: app.profile.language)
        }
    }

    private func startEmail() async {
        isBusy = true
        defer { isBusy = false }
        do {
            try await app.api.startEmailSignIn(email: email.trimmingCharacters(in: .whitespaces),
                                               language: app.profile.language)
            errorKey = nil
            stage = .code
        } catch {
            errorKey = Self.message(for: error)
        }
    }

    private func verifyEmail() async {
        await run(method: "email") {
            try await app.api.verifyEmailSignIn(email: email.trimmingCharacters(in: .whitespaces), code: code,
                                                language: app.profile.language)
        }
    }

    private func run(method: String, _ signIn: () async throws -> AuthSession) async {
        isBusy = true
        defer { isBusy = false }
        errorKey = nil
        do {
            let session = try await signIn()
            try await app.completeSignIn(session, method: method)
            onDone()
        } catch {
            errorKey = Self.message(for: error)
        }
    }

    private static func message(for error: Error) -> LocalizedStringKey {
        switch error as? APIError {
        case .unauthorized: "login.error.code"
        case .conflict: "login.error.conflict"
        case .rateLimited: "login.error.rate_limited"
        default: "login.error.network"
        }
    }

    // MARK: Apple nonce

    private static func randomNonce() -> String {
        var bytes = [UInt8](repeating: 0, count: 32)
        let status = SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes)
        if status != errSecSuccess { bytes = (0..<32).map { _ in UInt8.random(in: .min ... .max) } }
        return bytes.map { String(format: "%02x", $0) }.joined()
    }

    private static func sha256(_ input: String) -> String {
        SHA256.hash(data: Data(input.utf8)).map { String(format: "%02x", $0) }.joined()
    }
}
