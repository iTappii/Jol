import JoLFeatures
import JoLUI
import Sentry
import SwiftUI
import UIKit
@preconcurrency import UserNotifications

@main
struct JoLApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @State private var model: AppModel

    init() {
        Self.startSentry()
        JoLFont.registerBundledFonts()
        let model = AppModel.live()
        AppDelegate.model = model
        _model = State(initialValue: model)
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

/// The weather push (phase 4): Apple hands this phone its token, and a tap on the notification opens
/// the suggestion it is about. The permission itself is asked by the app (see `AppModel`).
final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    /// Set by `JoLApp` before the first scene.
    @MainActor static var model: AppModel?

    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        return true
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        Task { @MainActor in await Self.model?.didRegisterForRemoteNotifications(deviceToken: deviceToken) }
    }

    // A weather push that arrives while the app is open is still shown.
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
                                            willPresent notification: UNNotification) async
        -> UNNotificationPresentationOptions {
        [.banner, .list, .sound]
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
                                            didReceive response: UNNotificationResponse) async {
        let info = response.notification.request.content.userInfo
        let proposalID = info["proposal_id"] as? String
        let kind = info["kind"] as? String
        await MainActor.run { Self.model?.handleNotification(proposalID: proposalID, kind: kind) }
    }
}
