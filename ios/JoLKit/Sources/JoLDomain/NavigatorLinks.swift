import Foundation

/// "Open in navigator" (SSOT §7): Apple Maps, 2GIS, Google Maps by URL scheme.
/// `app` is tried first; `web` opens in the browser / store-free fallback when the app is absent.
public struct NavigatorLink: Equatable, Sendable {
    public let app: URL
    public let web: URL
}

public enum NavigatorLinks {
    public enum Mode: String, Sendable {
        case walking, driving, transit
    }

    public static func link(
        for navigator: NavigatorApp, to destination: Coordinate, name: String, mode: Mode = .walking
    ) -> NavigatorLink {
        let lat = format(destination.latitude)
        let lon = format(destination.longitude)
        switch navigator {
        case .apple:
            // maps.apple.com opens the Maps app directly; no fallback needed.
            let flag = switch mode {
            case .walking: "w"
            case .driving: "d"
            case .transit: "r"
            }
            let url = build("https://maps.apple.com/", [
                ("daddr", "\(lat),\(lon)"), ("q", name), ("dirflg", flag),
            ])
            return NavigatorLink(app: url, web: url)
        case .dgis:
            // 2GIS uses lon,lat order.
            let type = switch mode {
            case .walking: "pedestrian"
            case .driving: "car"
            case .transit: "bus"
            }
            let app = URL(string: "dgis://2gis.ru/routeSearch/rsType/\(type)/to/\(lon),\(lat)")!
            let web = URL(string: "https://2gis.kz/almaty/geo/\(lon)%2C\(lat)")!
            return NavigatorLink(app: app, web: web)
        case .google:
            let gmode = switch mode {
            case .walking: "walking"
            case .driving: "driving"
            case .transit: "transit"
            }
            let app = build("comgooglemaps://", [
                ("daddr", "\(lat),\(lon)"), ("directionsmode", gmode),
            ])
            let web = build("https://www.google.com/maps/dir/", [
                ("api", "1"), ("destination", "\(lat),\(lon)"), ("travelmode", gmode),
            ])
            return NavigatorLink(app: app, web: web)
        }
    }

    private static func format(_ value: Double) -> String {
        String(format: "%.6f", locale: Locale(identifier: "en_US_POSIX"), value)
    }

    private static func build(_ base: String, _ items: [(String, String)]) -> URL {
        var components = URLComponents(string: base)!
        components.queryItems = items.map { URLQueryItem(name: $0.0, value: $0.1) }
        return components.url!
    }
}
