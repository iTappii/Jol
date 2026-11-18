import JoLDomain
import JoLUI
import SwiftUI

// The six onboarding questions. Each step edits `TripDraft` in place.

struct DatesStep: View {
    @Binding var draft: TripDraft
    @State private var knowsDates = false

    var body: some View {
        VStack(alignment: .leading, spacing: JoLSpacing.m) {
            StepTitle("onboarding.dates.title", subtitle: "onboarding.dates.subtitle")
            Toggle(isOn: $knowsDates) { Text("onboarding.dates.know", bundle: .module).font(JoLFont.bodyStrong) }
                .tint(JoLColor.olive)
            if knowsDates {
                DatePicker(selection: startBinding, in: Calendar.current.startOfDay(for: .now)..., displayedComponents: .date) {
                    Text("onboarding.dates.start", bundle: .module)
                }
                .datePickerStyle(.graphical)
                .tint(JoLColor.accent)
                .jolCard()
            }
            Stepper(value: $draft.days, in: 1...TripDraft.maxDays) {
                Text("onboarding.days \(draft.days)", bundle: .module).font(JoLFont.bodyStrong)
            }
            .jolCard()
        }
        .onChange(of: knowsDates) { _, known in
            draft.startDate = known ? (draft.startDate ?? Calendar.current.date(byAdding: .day, value: 1, to: .now)) : nil
        }
    }

    private var startBinding: Binding<Date> {
        Binding(get: { draft.startDate ?? .now }, set: { draft.startDate = $0 })
    }
}

struct BudgetStep: View {
    @Binding var draft: TripDraft
    @State private var amountText = ""

    var body: some View {
        VStack(alignment: .leading, spacing: JoLSpacing.m) {
            StepTitle("onboarding.budget.title", subtitle: "onboarding.budget.subtitle")
            Picker(selection: $draft.currency) {
                ForEach(Currency.allCases) { Text(verbatim: "\($0.rawValue) \($0.symbol)").tag($0) }
            } label: { Text("profile.currency", bundle: .module) }
            .pickerStyle(.segmented)

            HStack {
                TextField(text: $amountText) { Text("onboarding.budget.amount", bundle: .module) }
                    .keyboardType(.numberPad)
                    .font(JoLFont.text(22, weight: .bold))
                Text(verbatim: draft.currency.symbol).font(JoLFont.text(22, weight: .bold))
            }
            .padding(JoLSpacing.m)
            .jolCard()

            Picker(selection: $draft.budgetScope) {
                Text("onboarding.budget.per_trip", bundle: .module).tag(BudgetScope.trip)
                Text("onboarding.budget.per_day", bundle: .module).tag(BudgetScope.day)
            } label: { EmptyView() }
            .pickerStyle(.segmented)

            Toggle(isOn: $draft.includesLodging) {
                Text("onboarding.budget.with_lodging", bundle: .module).font(JoLFont.bodyStrong)
            }
            .tint(JoLColor.olive)

            Text("onboarding.budget.or_level", bundle: .module)
                .font(JoLFont.caption)
                .foregroundStyle(JoLColor.textSecondary)
            FlowChips {
                ForEach(BudgetSegment.allCases) { segment in
                    Chip(.dynamic("segment.\(segment.rawValue)"), bundle: .module, isOn: draft.segment == segment) {
                        draft.segment = draft.segment == segment ? nil : segment
                        if draft.segment != nil { amountText = ""; draft.budgetAmount = nil }
                    }
                }
            }
        }
        .onAppear { amountText = draft.budgetAmount.map(String.init) ?? "" }
        .onChange(of: amountText) { _, text in
            let digits = text.filter(\.isNumber)
            if digits != text { amountText = digits }
            draft.budgetAmount = Int(digits)
            if draft.budgetAmount != nil { draft.segment = nil }
        }
    }
}

struct LodgingStep: View {
    @Binding var draft: TripDraft

    var body: some View {
        VStack(alignment: .leading, spacing: JoLSpacing.m) {
            StepTitle("onboarding.lodging.title", subtitle: "onboarding.lodging.subtitle")
            FlowChips {
                ForEach(LodgingMode.allCases) { mode in
                    Chip(.dynamic("lodging.\(mode.rawValue)"), bundle: .module, isOn: draft.lodgingMode == mode) {
                        draft.lodgingMode = mode
                        if mode != .ignore, draft.stays.isEmpty { draft.stays = [StayDraft()] }
                    }
                }
            }
            switch draft.lodgingMode {
            case .booked:
                ForEach($draft.stays) { $stay in
                    VStack(alignment: .leading, spacing: JoLSpacing.s) {
                        TextField(text: $stay.address) { Text("onboarding.lodging.address", bundle: .module) }
                            .textContentType(.fullStreetAddress)
                        PriceField(price: $stay.pricePerNight, currency: .KZT)
                    }
                    .padding(JoLSpacing.m)
                    .jolCard()
                }
                Button {
                    draft.stays.append(StayDraft())
                } label: { Label { Text("onboarding.lodging.add", bundle: .module) } icon: { Image(systemName: "plus") } }
                .buttonStyle(.jolSecondary)
                Text("onboarding.lodging.booked.hint", bundle: .module)
                    .font(JoLFont.caption)
                    .foregroundStyle(JoLColor.textSecondary)
            case .suggest:
                PriceField(price: Binding(get: { draft.stays.first?.pricePerNight },
                                          set: { price in
                                              if draft.stays.isEmpty { draft.stays = [StayDraft()] }
                                              draft.stays[0].pricePerNight = price
                                          }),
                           currency: .KZT)
                    .padding(JoLSpacing.m)
                    .jolCard()
                Text("onboarding.lodging.suggest.hint", bundle: .module)
                    .font(JoLFont.caption)
                    .foregroundStyle(JoLColor.textSecondary)
            case .ignore:
                EmptyView()
            }
        }
    }
}

/// Price per night in tenge (the server stores KZT).
struct PriceField: View {
    @Binding var price: Int?
    let currency: Currency
    @State private var text = ""

    var body: some View {
        HStack {
            TextField(text: $text) { Text("onboarding.lodging.price", bundle: .module) }
                .keyboardType(.numberPad)
            Text(verbatim: "\(currency.symbol) / ").foregroundStyle(JoLColor.textSecondary)
            Text("onboarding.lodging.night", bundle: .module).foregroundStyle(JoLColor.textSecondary)
        }
        .onAppear { text = price.map(String.init) ?? "" }
        .onChange(of: text) { _, new in
            let digits = new.filter(\.isNumber)
            if digits != new { text = digits }
            price = Int(digits)
        }
    }
}

struct PlacesStep: View {
    @Bindable var model: OnboardingViewModel

    var body: some View {
        VStack(alignment: .leading, spacing: JoLSpacing.m) {
            StepTitle("onboarding.places.title", subtitle: "onboarding.places.subtitle")
            if !model.selectedPlaces.isEmpty {
                FlowChips {
                    ForEach(model.selectedPlaces) { place in
                        Chip(LocalizedStringKey(place.name), isOn: true, action: { model.toggle(place: place.id) })
                    }
                }
            }
            TextField(text: $model.placeQuery) { Text("onboarding.places.search", bundle: .module) }
                .padding(JoLSpacing.m)
                .jolCard()
            if model.placeQuery.isEmpty {
                Text("onboarding.places.popular", bundle: .module)
                    .font(JoLFont.caption)
                    .foregroundStyle(JoLColor.textSecondary)
            }
            FlowChips {
                ForEach(model.searchResults) { place in
                    Chip(LocalizedStringKey(place.name), systemImage: "plus", isOn: false) {
                        model.toggle(place: place.id)
                        model.placeQuery = ""
                    }
                }
            }
        }
    }
}

struct DishesStep: View {
    @Bindable var model: OnboardingViewModel

    var body: some View {
        VStack(alignment: .leading, spacing: JoLSpacing.m) {
            StepTitle("onboarding.dishes.title", subtitle: "onboarding.dishes.subtitle")
            if model.dishes.isEmpty {
                ProgressView().frame(maxWidth: .infinity)
            }
            FlowChips {
                ForEach(model.dishes) { dish in
                    Chip(LocalizedStringKey(dish.name), isOn: model.draft.dishIDs.contains(dish.id)) {
                        model.toggle(dish: dish.id)
                    }
                }
            }
        }
    }
}

struct StyleStep: View {
    @Bindable var model: OnboardingViewModel

    var body: some View {
        VStack(alignment: .leading, spacing: JoLSpacing.m) {
            StepTitle("onboarding.style.title", subtitle: "onboarding.style.subtitle")
            FlowChips {
                ForEach(TripStyle.allCases) { style in
                    Chip(.dynamic("style.\(style.rawValue)"), bundle: .module, isOn: model.draft.styles.contains(style)) {
                        model.toggle(style: style)
                    }
                }
            }
            Text("onboarding.pace", bundle: .module).font(JoLFont.sectionTitle)
            Picker(selection: $model.draft.pace) {
                ForEach(TripPace.allCases) { Text(.dynamic("pace.\($0.rawValue)"), bundle: .module).tag($0) }
            } label: { EmptyView() }
            .pickerStyle(.segmented)
            Text("onboarding.transport", bundle: .module).font(JoLFont.sectionTitle)
            Picker(selection: $model.draft.transport) {
                ForEach(TripTransport.allCases) { Text(.dynamic("transport.\($0.rawValue)"), bundle: .module).tag($0) }
            } label: { EmptyView() }
            .pickerStyle(.segmented)
        }
    }
}
