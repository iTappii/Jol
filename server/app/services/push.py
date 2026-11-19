"""Push notifications through APNs (SSOT §5: the evening "tomorrow it rains — swap days?").

`ConsolePush` is the default (logs what it would send); `ApnsPush` talks HTTP/2 to Apple with a
provider token (ES256, key from the Apple developer account). Nothing here decides *when* to send:
see services/adapt.py."""

import logging
import time
from typing import Any, Literal, Protocol

import httpx
import jwt

from app.core.config import Settings

log = logging.getLogger("jol.push")

Result = Literal["ok", "invalid", "failed"]
#: APNs reasons that mean the token will never work again: forget it.
DEAD_TOKEN = {"BadDeviceToken", "Unregistered", "DeviceTokenNotForTopic", "ExpiredToken"}


class PushSender(Protocol):
    def send(self, token: str, title: str, body: str, data: dict[str, Any]) -> Result: ...


class ConsolePush:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str, dict[str, Any]]] = []

    def send(self, token: str, title: str, body: str, data: dict[str, Any]) -> Result:
        self.sent.append((token, title, body, data))
        log.info("push (not sent, no APNs key): %s | %s", title, body)
        return "ok"


class ApnsPush:
    HOST = "https://api.push.apple.com"
    SANDBOX = "https://api.sandbox.push.apple.com"

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.s = settings
        self.client = client or httpx.Client(http2=True, timeout=10.0)
        self._jwt: tuple[str, float] | None = None

    def _token(self) -> str:
        # Apple wants a fresh provider token between 20 and 60 minutes old
        if self._jwt is None or time.time() - self._jwt[1] > 45 * 60:
            key = self.s.apns_key.replace("\\n", "\n")
            token = jwt.encode(
                {"iss": self.s.apns_team_id, "iat": int(time.time())}, key, algorithm="ES256",
                headers={"kid": self.s.apns_key_id},
            )
            self._jwt = (token, time.time())
        return self._jwt[0]

    def send(self, token: str, title: str, body: str, data: dict[str, Any]) -> Result:
        host = self.SANDBOX if self.s.apns_sandbox else self.HOST
        payload = {
            "aps": {"alert": {"title": title, "body": body}, "sound": "default",
                    "category": "WEATHER_PROPOSAL", "thread-id": str(data.get("trip_id", ""))},
            **data,
        }
        headers = {
            "authorization": f"bearer {self._token()}", "apns-topic": self.s.apns_topic,
            "apns-push-type": "alert", "apns-priority": "10",
        }
        try:
            resp = self.client.post(f"{host}/3/device/{token}", json=payload, headers=headers)
        except httpx.HTTPError as exc:
            log.warning("APNs unreachable: %s", exc)
            return "failed"
        if resp.status_code == 200:
            return "ok"
        reason = ""
        try:
            reason = resp.json().get("reason", "")
        except ValueError:
            pass
        log.warning("APNs refused a push: %s %s", resp.status_code, reason)
        return "invalid" if (resp.status_code == 410 or reason in DEAD_TOKEN) else "failed"


def build_push(settings: Settings) -> PushSender:
    if settings.apns_key and settings.apns_key_id and settings.apns_team_id:
        return ApnsPush(settings)
    return ConsolePush()
