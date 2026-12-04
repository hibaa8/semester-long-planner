"""Google consent, Calendar availability, and approved schedule changes."""

import asyncio
from base64 import urlsafe_b64encode
from datetime import datetime, time, timedelta
from hashlib import sha256
import json
import os
from secrets import token_urlsafe
from time import time as now
from urllib.parse import urlencode, urlparse
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet, InvalidToken
import httpx

from .schema import Interval
from .sources import TERM_DATES
from .tracing import span


SCOPE = "https://www.googleapis.com/auth/calendar.freebusy"
WRITE_SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"
EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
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
        self.scope = {"calendar": SCOPE, "calendar_write": WRITE_SCOPE, "gmail": GMAIL_SCOPE}[service]
        prefix = f"GOOGLE_{service.upper()}"
        settings = ("CLIENT_ID", "CLIENT_SECRET", "REDIRECT_URI")
        options = tuple(os.getenv(f"{prefix}_{setting}") for setting in settings)
        if not any(options):
            options = tuple(os.getenv(f"GOOGLE_CALENDAR_{setting}") for setting in settings)
        self.client_id, self.client_secret, self.redirect = options
        key = os.getenv("PLANNER_TOKEN_ENCRYPTION_KEY")
        try:
            self.cipher = Fernet(key.encode()) if key else None
        except ValueError:
            self.cipher = None

    def configured(self):
        if not all((self.client_id, self.client_secret, self.redirect, self.cipher)):
            return False
        try:
            url = urlparse(self.redirect)
        except ValueError:
            return False
        return bool(url.hostname and (url.scheme == "https" or (url.scheme == "http" and url.hostname == "localhost")))

    def connect(self, user):
        if not self.configured():
            raise CalendarUnavailable("Google OAuth credentials or token encryption are missing or invalid on this server.")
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

    def owns_callback_state(self, state):
        key = sha256(state.encode()).hexdigest()
        return bool(self.store.get("calendar_states", self.service, key))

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
            raise CalendarUnavailable("Google consent could not be completed. Check the app’s OAuth settings and reconnect.") from None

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
        try:
            refresh = self.cipher.decrypt(connection["refresh_token"].encode()).decode()
        except InvalidToken:
            raise CalendarUnavailable("Reconnect the Google service to refresh its saved authorization.") from None
        token = await self.token(client, grant_type="refresh_token", refresh_token=refresh)
        return token["access_token"]


class GoogleCalendar(GoogleOAuth):
    async def busy(self, user, term, calendars):
        if set(calendars) != {"primary"}:
            raise CalendarUnavailable("Only the connected account’s primary calendar can be used for availability.")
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


def schedule_event_preview(user, plan):
    events = section_events(user, plan.recommended.candidate.sections)
    digest = sha256(json.dumps(events, sort_keys=True).encode()).hexdigest()
    return events, digest


def section_events(user, sections):
    events = []
    for section in sections:
        for meeting in section.meetings or []:
            key = f"{user}:{section.id}:{meeting.start.isoformat()}"
            events.append({
                "id": sha256(key.encode()).hexdigest(),
                "summary": f"{section.course_id} · {section.title}",
                "start": {"dateTime": meeting.start.isoformat()},
                "end": {"dateTime": meeting.end.isoformat()},
            })
    return events


async def add_schedule_events(service, user, events):
    async with httpx.AsyncClient(timeout=8, transport=service.transport) as client, asyncio.timeout(60):
        token = await service.access_token(client, user)
        slots = asyncio.Semaphore(4)

        async def insert(event):
            async with slots:
                try:
                    reply = await client.post(EVENTS_URL, headers={"Authorization": f"Bearer {token}"},
                                              json=event, params={"sendUpdates": "none"})
                    return "already_added" if reply.status_code == 409 else "added" if reply.is_success else "failed"
                except httpx.HTTPError:
                    return "failed"

        with span("tool", "Insert approved Google Calendar events", event_count=len(events)) as details:
            statuses = await asyncio.gather(*(insert(event) for event in events))
            report = {status: statuses.count(status) for status in ("added", "already_added", "failed")}
            details.update(report)
            return report


async def remove_schedule_events(service, user, events):
    """Use the same IDs as export, and preserve meetings edited in Google Calendar."""
    results = {}
    with span("tool", "Remove dropped class meetings from Google Calendar", event_count=len(events)) as details:
        try:
            async with httpx.AsyncClient(timeout=6, transport=service.transport) as client, asyncio.timeout(25):
                token = await service.access_token(client, user)
                headers = {"Authorization": f"Bearer {token}"}
                slots = asyncio.Semaphore(6)

                async def remove(event):
                    event_id = event["id"]
                    url = f"{EVENTS_URL}/{event_id}"
                    async with slots:
                        try:
                            lookup = await client.get(url, headers=headers)
                            if lookup.status_code in (404, 410):
                                results[event_id] = "absent"
                                return
                            lookup.raise_for_status()
                            saved = lookup.json()
                            if saved.get("status") == "cancelled":
                                results[event_id] = "absent"
                                return
                            if (saved.get("id") != event_id or saved.get("summary") != event["summary"]
                                or saved.get("attendees") or saved.get("recurringEventId") or saved.get("recurrence")
                                or any(datetime.fromisoformat(saved[key]["dateTime"]) !=
                                       datetime.fromisoformat(event[key]["dateTime"]) for key in ("start", "end"))):
                                results[event_id] = "skipped"
                                return
                            etag = saved.get("etag")
                            if not etag:
                                return
                            reply = await client.delete(url, headers={**headers, "If-Match": etag},
                                                        params={"sendUpdates": "none"})
                            if reply.status_code in (404, 410):
                                results[event_id] = "absent"
                            elif reply.status_code == 412:
                                results[event_id] = "skipped"
                            elif reply.is_success:
                                results[event_id] = "removed"
                        except (httpx.HTTPError, KeyError, ValueError, TypeError):
                            return

                await asyncio.gather(*(remove(event) for event in events))
        except (CalendarUnavailable, httpx.HTTPError, TimeoutError, ValueError, KeyError):
            pass
        counts = {status: sum(value == status for value in results.values()) for status in ("removed", "absent", "skipped")}
        details.update(**counts, pending=len(events) - len(results))
    return results
