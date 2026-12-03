"""Google Calendar consent and read-only FreeBusy."""

from base64 import urlsafe_b64encode
from datetime import datetime, time, timedelta
from hashlib import sha256
import os
from secrets import token_urlsafe
from time import time as now
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet, InvalidToken
import httpx

from .schema import Interval
from .sources import TERM_DATES
from .tracing import span


SCOPE = "https://www.googleapis.com/auth/calendar.freebusy"
GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.send"
TOKEN_URL = "https://oauth2.googleapis.com/token"
FREEBUSY_URL = "https://www.googleapis.com/calendar/v3/freeBusy"


class CalendarUnavailable(Exception):
    pass


class GoogleOAuth:
    def __init__(self, store, transport=None, *, service="calendar"):
        self.store = store
        self.transport = transport
        self.service = service
        self.scope = SCOPE if service == "calendar" else GMAIL_SCOPE
        prefix = f"GOOGLE_{service.upper()}"
        self.client_id = os.getenv(f"{prefix}_CLIENT_ID")
        self.client_secret = os.getenv(f"{prefix}_CLIENT_SECRET")
        self.redirect = os.getenv(f"{prefix}_REDIRECT_URI")
        key = os.getenv("PLANNER_TOKEN_ENCRYPTION_KEY")
        self.cipher = Fernet(key.encode()) if key else None

    def configured(self):
        return all((self.client_id, self.client_secret, self.redirect, self.cipher))

    def connect(self, user):
        if not self.configured():
            raise CalendarUnavailable("Google authorization is unavailable on this server.")
        state, verifier = token_urlsafe(32), token_urlsafe(48)
        key = sha256(state.encode()).hexdigest()
        challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        self.store.put("calendar_states", self.service, key, {
            "user": str(user), "expires": now() + 600, "verifier": verifier,
        })
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": self.client_id, "redirect_uri": self.redirect, "response_type": "code",
            "scope": self.scope, "state": state, "access_type": "offline", "prompt": "consent",
            "code_challenge": challenge, "code_challenge_method": "S256",
        })

    async def callback(self, state, code):
        if not self.configured():
            raise CalendarUnavailable("Google authorization is unavailable on this server.")
        key = sha256(state.encode()).hexdigest()
        with self.store.transaction():
            saved = self.store.get("calendar_states", self.service, key)
            self.store.delete("calendar_states", self.service, key)
        if not saved or saved["expires"] < now() or not code:
            raise CalendarUnavailable("Calendar consent expired or was not granted.")
        try:
            async with httpx.AsyncClient(timeout=6, transport=self.transport) as client:
                token = await self.token(client, code=code, code_verifier=saved["verifier"],
                                         grant_type="authorization_code", redirect_uri=self.redirect)
                if self.scope not in token.get("scope", "").split() or not token.get("refresh_token"):
                    raise CalendarUnavailable("Google did not grant the requested ongoing access.")
                encrypted = self.cipher.encrypt(token["refresh_token"].encode()).decode()
                self.store.put("calendar_connections", saved["user"], self.service, {"refresh_token": encrypted})
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            raise CalendarUnavailable("Google Calendar consent could not be completed.") from None

    async def token(self, client, **fields):
        response = await client.post(TOKEN_URL, data={
            "client_id": self.client_id, "client_secret": self.client_secret, **fields,
        })
        response.raise_for_status()
        return response.json()

    async def access_token(self, client, user):
        connection = self.store.get("calendar_connections", user, self.service)
        if not (self.configured() and connection):
            raise CalendarUnavailable("Connect the Google service first.")
        refresh = self.cipher.decrypt(connection["refresh_token"].encode()).decode()
        token = await self.token(client, grant_type="refresh_token", refresh_token=refresh)
        return token["access_token"]


class GoogleCalendar(GoogleOAuth):
    async def busy(self, user, term, calendars):
        connection = self.store.get("calendar_connections", user, self.service)
        if not (self.configured() and connection):
            raise CalendarUnavailable("Connect Google Calendar first, or use manual availability.")
        if term not in TERM_DATES:
            raise CalendarUnavailable("Term dates are unavailable. Use manual availability.")
        start, end, *_ = TERM_DATES[term]
        zone = ZoneInfo("America/New_York")
        window_start = datetime.combine(start, time.min, zone)
        window_end = datetime.combine(end + timedelta(days=1), time.min, zone)
        try:
            async with httpx.AsyncClient(timeout=6, transport=self.transport) as client:
                token = await self.access_token(client, user)
                with span("tool", "Google Calendar FreeBusy", calendars=len(calendars)) as details:
                    response = await client.post(FREEBUSY_URL, headers={
                        "Authorization": f"Bearer {token}",
                    }, json={
                        "timeMin": window_start.isoformat(), "timeMax": window_end.isoformat(),
                        "timeZone": str(zone), "items": [{"id": value} for value in calendars],
                    })
                    details["http_status"] = response.status_code
                    response.raise_for_status()
                    results = response.json()["calendars"]
                    if any(value not in results or results[value].get("errors") for value in calendars):
                        raise CalendarUnavailable("Calendar access is incomplete. Provide your availability manually.")
                    blocks = [Interval.model_validate(entry) for value in calendars for entry in results[value]["busy"]]
                    details["busy_blocks"] = len(blocks)
                    return blocks
        except (httpx.HTTPError, ValueError, TypeError, KeyError, InvalidToken):
            raise CalendarUnavailable("Calendar fetch failed. Reconnect Google Calendar or use manual availability.") from None
