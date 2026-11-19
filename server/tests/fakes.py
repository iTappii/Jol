"""Stand-ins for the network services, injected through FastAPI dependency overrides."""

from datetime import date

from app.domain.trip.types import DayWeather, Point
from app.models.enums import AuthProvider
from app.services.oauth import IdentityError, VerifiedIdentity


class FakeWeather:
    """`forecast` is the city's, by date; `cells` the other cells' (key -> date -> weather);
    `current` and `hourly` feed the refresh jobs."""

    def __init__(self, forecast: dict[date, DayWeather] | None = None, ok: bool = True,
                 cells: dict | None = None, current: dict | None = None,
                 hourly: dict | None = None):
        self.data, self.ok, self.calls = forecast or {}, ok, 0
        self.cells, self.now, self.hours = cells or {}, current or {}, hourly or {}
        self.cell_calls = 0

    def forecast(self, start, days, today):
        self.calls += 1
        return self.data, self.ok

    def daily_cells(self, cells, today):
        self.cell_calls += 1
        data = {c.key: self.cells.get(c.key, self.data) for c in cells}
        return data, self.ok

    def hourly_cells(self, cells, today):
        return {c.key: self.hours.get(c.key, []) for c in cells}, self.ok

    def current_cells(self, cells):
        return {c.key: self.now[c.key] for c in cells if c.key in self.now}, self.ok


class FakeGeocoder:
    def __init__(self, known: dict[str, Point] | None = None):
        self.known, self.asked = known or {}, []

    def locate(self, address):
        self.asked.append(address)
        return self.known.get(address)


class RecordingSender:
    """E-mail sender that remembers the last code per address."""

    def __init__(self):
        self.codes: dict[str, str] = {}
        self.sent = 0

    def send_code(self, to, code, lang):
        self.codes[to] = code
        self.sent += 1


class FakeVerifier:
    """Accepts tokens of the form 'sub|email|verified' (verified = true/false)."""

    def __init__(self, provider: AuthProvider):
        self.provider = provider
        self.nonces: list[str | None] = []

    def verify(self, token, *, nonce=None):
        self.nonces.append(nonce)
        try:
            sub, email, verified = token.split("|")
        except ValueError:
            raise IdentityError("bad token") from None
        return VerifiedIdentity(self.provider, sub, email or None, verified == "true")
