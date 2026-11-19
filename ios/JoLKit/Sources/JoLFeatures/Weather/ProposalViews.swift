import JoLDomain
import JoLUI
import SwiftUI
import UIKit

/// A suggestion about the plan as a whole, on the trip overview: tap to see it and answer.
struct ProposalCard: View {
    let proposal: PlanProposal
    let onOpen: () -> Void

    var body: some View {
        Button(action: onOpen) {
            HStack(alignment: .top, spacing: JoLSpacing.s) {
                Image(systemName: proposal.kind.symbol)
                    .foregroundStyle(JoLColor.accent)
                    .frame(width: 28)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 4) {
                    Text(verbatim: proposal.title)
                        .font(JoLFont.bodyStrong)
                        .foregroundStyle(JoLColor.text)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                    Text("proposal.card.cta", bundle: .module)
                        .font(JoLFont.caption)
                        .foregroundStyle(JoLColor.accent)
                }
                Spacer(minLength: 0)
                Image(systemName: "chevron.right")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(JoLColor.textSecondary)
                    .accessibilityHidden(true)
            }
            .padding(JoLSpacing.m)
            .frame(maxWidth: .infinity, minHeight: JoLSize.minTap, alignment: .leading)
            .background(JoLColor.accentSoft, in: RoundedRectangle(cornerRadius: JoLRadius.card,
                                                                  style: .continuous))
        }
        .buttonStyle(.plain)
    }
}

/// "Идёт дождь — вместо «Панфилова» зайти в «Музей»?" on the Today screen, where the weather banner
/// of the day lives: one tap to go indoors, or look at the other places.
struct RainSuggestionBanner: View {
    @Environment(AppModel.self) private var app
    let proposal: PlanProposal

    @State private var busy = false
    @State private var errorText: String?

    var body: some View {
        VStack(alignment: .leading, spacing: JoLSpacing.s) {
            Label {
                Text(verbatim: proposal.title)
                    .font(JoLFont.bodyStrong)
                    .fixedSize(horizontal: false, vertical: true)
            } icon: {
                Image(systemName: "cloud.rain.fill").foregroundStyle(JoLColor.accent)
            }
            .foregroundStyle(JoLColor.text)
            if let errorText {
                Text(verbatim: errorText).font(JoLFont.caption).foregroundStyle(JoLColor.accent)
            }
            HStack(spacing: JoLSpacing.s) {
                Button { Task { await accept() } } label: {
                    if busy { ProgressView().tint(.white) } else { Text("proposal.accept.indoor", bundle: .module) }
                }
                .buttonStyle(.jolPrimary)
                .disabled(busy)
                Button { app.presentedProposal = proposal } label: {
                    Text("proposal.banner.details", bundle: .module)
                }
                .buttonStyle(.jolSecondary)
                .disabled(busy)
            }
        }
        .padding(JoLSpacing.m)
        .background(JoLColor.accentSoft, in: RoundedRectangle(cornerRadius: JoLRadius.card, style: .continuous))
    }

    private func accept() async {
        busy = true
        errorText = nil
        defer { busy = false }
        do {
            try await app.accept(proposal, alternative: proposal.alternatives.first)
        } catch EditFailure.rejected(let message) {
            errorText = message
        } catch EditFailure.conflict {
            errorText = String(localized: "edit.error.conflict", bundle: .module)
        } catch {
            errorText = String(localized: "edit.error.offline", bundle: .module)
        }
    }
}

/// Shown once, right after the trip was saved: why we want to send a notification, then the system
/// prompt (SSOT §5). Declining here asks the system for nothing.
struct NotificationPrimerSheet: View {
    @Environment(AppModel.self) private var app
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: JoLSpacing.m) {
            Image(systemName: "cloud.sun.rain.fill")
                .font(.system(size: 34))
                .foregroundStyle(JoLColor.accent)
                .frame(width: 72, height: 72)
                .background(JoLColor.accentSoft, in: Circle())
                .accessibilityHidden(true)
            Text("notifications.primer.title", bundle: .module)
                .font(JoLFont.screenTitle)
                .foregroundStyle(JoLColor.text)
            Text("notifications.primer.message", bundle: .module)
                .font(JoLFont.body)
                .foregroundStyle(JoLColor.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: JoLSpacing.m)
            Button {
                Task {
                    await app.requestNotifications()
                    dismiss()
                }
            } label: { Text("notifications.primer.allow", bundle: .module) }
                .buttonStyle(.jolPrimary)
            Button { dismiss() } label: { Text("notifications.primer.later", bundle: .module) }
                .buttonStyle(.jolSecondary)
        }
        .padding(JoLSpacing.edge)
        .jolScreenBackground()
        .onAppear { app.analytics.track(.screen("notifications_primer")) }
    }
}

/// Profile row: whether weather alerts can reach this phone, and the way to turn them on.
struct NotificationsRow: View {
    @Environment(AppModel.self) private var app
    @Environment(\.openURL) private var openURL

    var body: some View {
        switch app.notificationStatus {
        case .authorized:
            LabeledContent {
                Text("notifications.row.on", bundle: .module)
            } label: {
                label
            }
        case .notDetermined:
            Button { Task { await app.requestNotifications() } } label: {
                HStack {
                    label
                    Spacer()
                    Text("notifications.row.turn_on", bundle: .module).foregroundStyle(JoLColor.accent)
                }
            }
        case .denied:
            Button {
                if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
            } label: {
                HStack {
                    label
                    Spacer()
                    Text("notifications.row.off", bundle: .module).foregroundStyle(JoLColor.textSecondary)
                }
            }
        case .unknown:
            EmptyView()
        }
    }

    private var label: some View {
        Label { Text("notifications.row.title", bundle: .module) } icon: { Image(systemName: "bell") }
    }
}
