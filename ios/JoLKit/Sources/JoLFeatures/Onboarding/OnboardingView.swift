import JoLDomain
import JoLUI
import SwiftUI

/// Start → six steps with a progress bar → "Building your route". The first two steps are required.
struct OnboardingView: View {
    @Environment(AppModel.self) private var app
    @Environment(\.dismiss) private var dismiss
    @State private var model: OnboardingViewModel

    init(currency: Currency) {
        _model = State(initialValue: OnboardingViewModel(currency: currency))
    }

    var body: some View {
        VStack(spacing: 0) {
            header
            ScrollView {
                stepContent
                    .padding(.horizontal, JoLSpacing.edge)
                    .padding(.top, JoLSpacing.m)
                    .padding(.bottom, JoLSpacing.xl)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .scrollDismissesKeyboard(.interactively)
            footer
        }
        .jolScreenBackground()
        .overlay { if model.isGenerating { BuildingRouteView(days: model.draft.days) } }
        .task { await model.loadCatalog(app: app) }
        .onAppear { model.trackStep(app) }
        .alert(Text("onboarding.error.title", bundle: .module), isPresented: errorBinding) {
            Button { Task { await finish(await model.generate(app: app)) } } label: {
                Text("common.retry", bundle: .module)
            }
            Button(role: .cancel) {} label: { Text("common.cancel", bundle: .module) }
        } message: {
            Text(model.errorText ?? "")
        }
        .animation(.default, value: model.step)
    }

    private var errorBinding: Binding<Bool> {
        Binding(get: { model.errorText != nil }, set: { if !$0 { model.errorText = nil } })
    }

    private func finish(_ built: Bool) async {
        if built { dismiss() }
    }

    // MARK: Chrome

    private var header: some View {
        VStack(spacing: JoLSpacing.s) {
            HStack {
                Button {
                    if model.step == 0 { dismiss() } else { model.back() }
                } label: {
                    Image(systemName: model.step == 0 ? "xmark" : "chevron.left")
                        .font(.system(size: 17, weight: .semibold))
                        .frame(width: JoLSize.minTap, height: JoLSize.minTap)
                }
                .accessibilityLabel(Text(LocalizedStringKey(model.step == 0 ? "common.close" : "common.back"), bundle: .module))
                Spacer()
                Text("onboarding.step \(model.step + 1) \(OnboardingViewModel.stepCount)", bundle: .module)
                    .font(JoLFont.caption)
                    .foregroundStyle(JoLColor.textSecondary)
                Spacer()
                if model.canSkip {
                    Button { Task { await finish(await model.skipRemaining(app: app)) } } label: {
                        Text("onboarding.skip", bundle: .module).font(JoLFont.bodyStrong)
                    }
                    .frame(minWidth: JoLSize.minTap, minHeight: JoLSize.minTap)
                } else {
                    Color.clear.frame(width: JoLSize.minTap, height: JoLSize.minTap)
                }
            }
            ProgressView(value: model.progress)
                .tint(JoLColor.accent)
                .padding(.horizontal, JoLSpacing.edge)
        }
        .foregroundStyle(JoLColor.text)
    }

    private var footer: some View {
        VStack(spacing: JoLSpacing.s) {
            if model.canSkip {
                Text("onboarding.skip.hint", bundle: .module)
                    .font(JoLFont.caption)
                    .foregroundStyle(JoLColor.textSecondary)
            }
            Button {
                Task { await finish(await model.next(app: app)) }
            } label: {
                Text(LocalizedStringKey(model.isLastStep ? "onboarding.build" : "common.next"), bundle: .module)
            }
            .buttonStyle(.jolPrimary)
            .disabled(!model.canContinue)
            .opacity(model.canContinue ? 1 : 0.45)
        }
        .padding(.horizontal, JoLSpacing.edge)
        .padding(.vertical, JoLSpacing.m)
        .background(JoLColor.background)
    }

    @ViewBuilder
    private var stepContent: some View {
        switch model.step {
        case 0: DatesStep(draft: $model.draft)
        case 1: BudgetStep(draft: $model.draft)
        case 2: LodgingStep(draft: $model.draft)
        case 3: PlacesStep(model: model)
        case 4: DishesStep(model: model)
        default: StyleStep(model: model)
        }
    }
}

// MARK: - Shared bits

struct StepTitle: View {
    let title: LocalizedStringKey
    let subtitle: LocalizedStringKey?

    init(_ title: LocalizedStringKey, subtitle: LocalizedStringKey? = nil) {
        self.title = title
        self.subtitle = subtitle
    }

    var body: some View {
        VStack(alignment: .leading, spacing: JoLSpacing.s) {
            Text(title, bundle: .module)
                .font(JoLFont.screenTitle)
                .foregroundStyle(JoLColor.text)
            if let subtitle {
                Text(subtitle, bundle: .module)
                    .font(JoLFont.body)
                    .foregroundStyle(JoLColor.textSecondary)
            }
        }
        .padding(.bottom, JoLSpacing.s)
    }
}

/// Wrapping row of chips.
struct FlowChips<Content: View>: View {
    @ViewBuilder var content: Content

    var body: some View {
        FlowLayout(spacing: JoLSpacing.s) { content }
    }
}

struct FlowLayout: Layout {
    var spacing: CGFloat = 8

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        arrange(proposal.width ?? 320, subviews).size
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let result = arrange(bounds.width, subviews)
        for (subview, origin) in zip(subviews, result.origins) {
            subview.place(at: CGPoint(x: bounds.minX + origin.x, y: bounds.minY + origin.y), proposal: .unspecified)
        }
    }

    private func arrange(_ width: CGFloat, _ subviews: Subviews) -> (size: CGSize, origins: [CGPoint]) {
        var origins: [CGPoint] = []
        var x: CGFloat = 0, y: CGFloat = 0, rowHeight: CGFloat = 0, maxX: CGFloat = 0
        for subview in subviews {
            let size = subview.sizeThatFits(.unspecified)
            if x > 0, x + size.width > width {
                x = 0
                y += rowHeight + spacing
                rowHeight = 0
            }
            origins.append(CGPoint(x: x, y: y))
            x += size.width + spacing
            maxX = max(maxX, x - spacing)
            rowHeight = max(rowHeight, size.height)
        }
        return (CGSize(width: maxX, height: y + rowHeight), origins)
    }
}

struct BuildingRouteView: View {
    let days: Int

    var body: some View {
        VStack(spacing: JoLSpacing.m) {
            ProgressView().controlSize(.large).tint(JoLColor.accent)
            Text("onboarding.building.title", bundle: .module)
                .font(JoLFont.screenTitle)
                .foregroundStyle(JoLColor.text)
            Text("onboarding.building.message \(days)", bundle: .module)
                .font(JoLFont.body)
                .foregroundStyle(JoLColor.textSecondary)
                .multilineTextAlignment(.center)
        }
        .padding(JoLSpacing.l)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(JoLColor.background.ignoresSafeArea())
        .transition(.opacity)
    }
}
