import CoreLocation
import Foundation
import JoLDomain
import MapLibre
import Observation

/// Downloads the Almaty map (and an overview of the excursions) for use without network:
/// roaming and mountains are the normal case for our tourists (SSOT §10, §13).
@MainActor
@Observable
public final class OfflineMapManager {
    public enum Status: Equatable {
        case idle
        case downloading(progress: Double)
        case ready
        case failed(String)
    }

    public private(set) var status: Status = .idle

    @ObservationIgnored private var observers: [NSObjectProtocol] = []
    @ObservationIgnored private var packsObservation: NSKeyValueObservation?
    @ObservationIgnored private var pending: (regions: [OfflineRegion], styleURL: URL)?
    @ObservationIgnored private var packsLoaded = false

    public init() {
        let center = NotificationCenter.default
        observers.append(center.addObserver(forName: .MLNOfflinePackProgressChanged, object: nil,
                                            queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.refresh() }
        })
        observers.append(center.addObserver(forName: .MLNOfflinePackError, object: nil,
                                            queue: .main) { [weak self] note in
            let error = note.userInfo?[MLNOfflinePackUserInfoKey.error] as? NSError
            let message = error?.localizedDescription ?? "offline pack error"
            MainActor.assumeIsolated { self?.status = .failed(message) }
        })
        // Packs load asynchronously from disk; start once they are known.
        packsObservation = MLNOfflineStorage.shared.observe(\.packs, options: [.initial, .new]) {
            [weak self] _, _ in
            MainActor.assumeIsolated {
                guard let self, MLNOfflineStorage.shared.packs != nil else { return }
                self.packsLoaded = true
                if let pending = self.pending {
                    self.pending = nil
                    self.ensureDownloaded(regions: pending.regions, styleURL: pending.styleURL)
                } else {
                    self.refresh()
                }
            }
        }
    }

    /// Idempotent: resumes unfinished packs and adds missing ones. Call after config loads.
    public func ensureDownloaded(regions: [OfflineRegion], styleURL: URL) {
        guard packsLoaded, let packs = MLNOfflineStorage.shared.packs else {
            pending = (regions, styleURL)
            return
        }
        for region in regions {
            let key = Self.contextKey(region: region, styleURL: styleURL)
            if let pack = packs.first(where: { Self.key(of: $0) == key }) {
                if pack.state != .complete { pack.resume() }
                continue
            }
            let bounds = MLNCoordinateBounds(
                sw: CLLocationCoordinate2D(latitude: region.southWest.latitude,
                                           longitude: region.southWest.longitude),
                ne: CLLocationCoordinate2D(latitude: region.northEast.latitude,
                                           longitude: region.northEast.longitude)
            )
            let pyramid = MLNTilePyramidOfflineRegion(
                styleURL: styleURL, bounds: bounds,
                fromZoomLevel: region.minZoom, toZoomLevel: region.maxZoom
            )
            MLNOfflineStorage.shared.addPack(for: pyramid, withContext: Data(key.utf8)) {
                [weak self] pack, error in
                MainActor.assumeIsolated {
                    if let error {
                        self?.status = .failed(error.localizedDescription)
                        return
                    }
                    pack?.resume()
                    self?.refresh()
                }
            }
        }
        // Drop packs for an old style (e.g. language switch) so storage does not grow.
        let wanted = Set(regions.map { Self.contextKey(region: $0, styleURL: styleURL) })
        for pack in packs where !wanted.contains(Self.key(of: pack)) {
            MLNOfflineStorage.shared.removePack(pack, withCompletionHandler: nil)
        }
        refresh()
    }

    private func refresh() {
        guard let packs = MLNOfflineStorage.shared.packs, !packs.isEmpty else { return }
        var done: UInt64 = 0
        var expected: UInt64 = 0
        var allComplete = true
        for pack in packs {
            let p = pack.progress
            done += p.countOfResourcesCompleted
            expected += max(p.countOfResourcesExpected, p.countOfResourcesCompleted)
            if pack.state != .complete { allComplete = false }
        }
        if allComplete {
            status = .ready
        } else if expected > 0 {
            status = .downloading(progress: Double(done) / Double(expected))
        }
    }

    private static func contextKey(region: OfflineRegion, styleURL: URL) -> String {
        "\(region.id)|\(styleURL.absoluteString)"
    }

    private static func key(of pack: MLNOfflinePack) -> String {
        String(data: pack.context, encoding: .utf8) ?? ""
    }
}
