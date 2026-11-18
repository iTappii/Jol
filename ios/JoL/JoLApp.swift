import JoLFeatures
import JoLUI
import Sentry
import SwiftUI

@main
struct JoLApp: App {
    @State private var model: AppModel

    init() {
        Self.startSentry()
        JoLFont.registerBundledFonts()
        _model = State(initialValue: AppModel.live())
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(model)
        }
    }

    private static func startSentry() {
        guard
            let dsn = Bundle.main.object(forInfoDictionaryKey: "JOLSentryDSN") as? String,
            !dsn.isEmpty
        else { return }
        SentrySDK.start { options in
            options.dsn = dsn
            options.tracesSampleRate = 0.1
            #if DEBUG
            options.environment = "debug"
            #else
            options.environment = "release"
            #endif
        }
    }
}
