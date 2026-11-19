import Foundation
import SwiftData

/// One cached API answer (config, place list, place card) as JSON.
@Model
final class CachedEntry {
    @Attribute(.unique) var key: String
    var payload: Data
    var updatedAt: Date

    init(key: String, payload: Data, updatedAt: Date = .now) {
        self.key = key
        self.payload = payload
        self.updatedAt = updatedAt
    }
}

/// SwiftData cache so the map pins and opened cards survive without network (SSOT §10).
/// Phase 3 keeps the trip plan and the queue of offline edits in it too (JSON per key).
@MainActor
public final class CacheStore {
    private let container: ModelContainer
    private var context: ModelContext { container.mainContext }
    private let encoder = JSONEncoder()
    private let decoder = JSONDecoder()

    public init(inMemory: Bool = false) throws {
        let config = ModelConfiguration("JoLCache", isStoredInMemoryOnly: inMemory)
        container = try ModelContainer(for: CachedEntry.self, configurations: config)
    }

    /// Falls back to an in-memory store if the on-disk one cannot be opened.
    public static func makeDefault() -> CacheStore {
        if let store = try? CacheStore() { return store }
        // swiftlint:disable:next force_try
        return try! CacheStore(inMemory: true)
    }

    public func save<T: Encodable>(_ value: T, key: String) {
        guard let data = try? encoder.encode(value) else { return }
        let descriptor = FetchDescriptor<CachedEntry>(predicate: #Predicate { $0.key == key })
        if let existing = try? context.fetch(descriptor).first {
            existing.payload = data
            existing.updatedAt = .now
        } else {
            context.insert(CachedEntry(key: key, payload: data))
        }
        try? context.save()
    }

    public func remove(key: String) {
        let descriptor = FetchDescriptor<CachedEntry>(predicate: #Predicate { $0.key == key })
        if let existing = try? context.fetch(descriptor) {
            for entry in existing { context.delete(entry) }
            try? context.save()
        }
    }

    public func load<T: Decodable>(_ type: T.Type, key: String) -> (value: T, updatedAt: Date)? {
        let descriptor = FetchDescriptor<CachedEntry>(predicate: #Predicate { $0.key == key })
        guard
            let entry = try? context.fetch(descriptor).first,
            let value = try? decoder.decode(T.self, from: entry.payload)
        else { return nil }
        return (value, entry.updatedAt)
    }
}
