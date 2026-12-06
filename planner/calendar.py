"""Google consent, Calendar availability, and approved schedule changes."""

import asyncio
from base64 import urlsafe_b64encode
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json
import os
import re
from secrets import token_urlsafe
from time import time as now
from urllib.parse import urlencode, urlparse
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet, InvalidToken
import httpx

from .directory import merge_directory
from .schema import Interval
from .sources import TERM_DATES, meetings_for
from .tracing import span


SCOPE = "https://www.googleapis.com/auth/calendar.freebusy"
WRITE_SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"
EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.send"
TOKEN_URL = "https://oauth2.googleapis.com/token"
FREEBUSY_URL = "https://www.googleapis.com/calendar/v3/freeBusy"


class CalendarUnavailable(Exception):
    pass


AVAILABILITY_QUESTION = re.compile(
    r"^\s*(?:when am i|what times? am i|show (?:me )?my) (?P<kind>free|busy|available)\b"
    r"(?P<window>[^?.!]*?)[?.!\s]*$", re.I,
)
FIRST_WEEK = re.compile(
    r"(?:the )?first week (?:(?:of|in) )?"
    r"(january|february|march|april|may|june|july|august|september|october|november|december)"
    r"(?: (20\d\d))?", re.I,
)


def availability_request(question, today):
    """Interpret bounded, first-person availability questions in New York dates."""
    match = AVAILABILITY_QUESTION.fullmatch(question)
    if not match:
        return None
    raw = match["window"].strip().casefold()
    calendar_named = bool(re.search(r"\bon (?:my |primary )?(?:google )?calendar\b", raw))
    window = re.sub(r"\bon (?:my |primary )?(?:google )?calendar\b|\btimes\b", "", raw).strip()
    free = match["kind"].lower() != "busy"
    if window in {"today", "tomorrow"}:
        start = today + timedelta(days=int(window == "tomorrow"))
        return free, start, start + timedelta(days=1)
    if window in {"this week", "next week"}:
        start = today - timedelta(days=today.weekday()) + timedelta(days=7 * int(window == "next week"))
        return free, start, start + timedelta(days=7)
    if first_week := FIRST_WEEK.fullmatch(window):
        month = datetime.strptime(first_week[1], "%B").month
        start = date(int(first_week[2] or today.year), month, 1)
        if not first_week[2] and (start + timedelta(days=7)) <= today:
            start = start.replace(year=start.year + 1)
        return free, start, start + timedelta(days=7)
    if not window or calendar_named:
        return free, None, None
    return None


def availability_message(free, start, end, blocks):
    clipped = sorted((max(start, block.start), min(end, block.end)) for block in blocks
                     if block.start < end and start < block.end)
    periods = []
    cursor = start
    for begin, finish in clipped:
        if free and cursor < begin:
            periods.append((cursor, begin))
        if not free:
            if periods and begin <= periods[-1][1]:
                periods[-1] = periods[-1][0], max(periods[-1][1], finish)
            else:
                periods.append((begin, finish))
        cursor = max(cursor, finish)
    if free and cursor < end:
        periods.append((cursor, end))
    dates = f"{start:%b %-d}–{end - timedelta(days=1):%b %-d, %Y}"
    if not periods:
        return f"Your primary Google Calendar has no {'free windows' if free else 'busy blocks'} for {dates} (ET)."
    lines = [f"**{'Free windows' if free else 'Busy times'} on your primary Google Calendar for {dates} (ET)**", ""]
    for begin, finish in periods[:20]:
        begin, finish = begin.astimezone(start.tzinfo), finish.astimezone(start.tzinfo)
        finish_format = "%-I:%M %p" if finish.date() == begin.date() else "%a, %b %-d at %-I:%M %p"
        lines.append(f"- {begin:%a, %b %-d at %-I:%M %p} to {finish:{finish_format}}")
    if len(periods) > 20:
        lines.extend(("", f"{len(periods) - 20} more windows. Ask about a specific day to see a shorter list."))
    return "\n".join(lines)


class GoogleOAuth:
    def __init__(self, store, transport=None, *, service="calendar"):
        self.store = store
        self.transport = transport
        self.service = service
        self.scope = {"calendar": SCOPE, "calendar_write": WRITE_SCOPE, "gmail": GMAIL_SCOPE}[service]
        self.scopes = (WRITE_SCOPE, SCOPE) if service == "calendar_write" else (self.scope,)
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
            "scope": " ".join(self.scopes), "state": state, "access_type": "offline", "prompt": "consent select_account",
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
                granted = token.get("scope", "").split()
                if self.scope not in granted or not token.get("refresh_token"):
                    raise CalendarUnavailable("Google did not grant the requested ongoing access.")
                encrypted = self.cipher.encrypt(token["refresh_token"].encode()).decode()
                owner = saved["user"]
                connection = {"refresh_token": encrypted, "grant_service": self.service}
                with self.store.transaction():
                    self.store.put("calendar_connections", owner, self.service, connection)
                    if self.service == "calendar_write" and SCOPE in granted:
                        available = self.store.get("calendar_connections", owner, "calendar")
                        if available is None or available.get("grant_service") == self.service:
                            self.store.put("calendar_connections", owner, "calendar", connection)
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
        grant = self
        if self.service == "calendar" and connection.get("grant_service") == "calendar_write":
            grant = GoogleOAuth(self.store, self.transport, service="calendar_write")
        if not grant.configured():
            raise CalendarUnavailable("Reconnect Google Calendar to restore availability.")
        try:
            token = await grant.token(client, grant_type="refresh_token", refresh_token=refresh)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 400 and exc.response.json().get("error") == "invalid_grant":
                services = ("calendar", "calendar_write") if grant.service == "calendar_write" else (self.service,)
                with self.store.transaction():
                    for service in services:
                        if self.store.get("calendar_connections", user, service) == connection:
                            self.store.delete("calendar_connections", user, service)
                raise CalendarUnavailable("Google authorization expired. Reconnect in Connected accounts.") from None
            raise
        return token["access_token"]


class GoogleCalendar(GoogleOAuth):
    async def busy(self, user, term, calendars):
        if term not in TERM_DATES:
            raise CalendarUnavailable("The term dates needed to check Google Calendar are unavailable.")
        start, end, *_ = TERM_DATES[term]
        zone = ZoneInfo("America/New_York")
        return await self.busy_between(user, datetime.combine(start, time.min, zone),
                                       datetime.combine(end + timedelta(days=1), time.min, zone), calendars)

    async def busy_between(self, user, window_start, window_end, calendars):
        if set(calendars) != {"primary"}:
            raise CalendarUnavailable("Only the connected account’s primary calendar can be used for availability.")
        connection = self.store.get("calendar_connections", user, self.service)
        if not connection:
            raise CalendarUnavailable("Connect Calendar availability in Connected accounts first.")
        if not self.configured():
            raise CalendarUnavailable("The server cannot check your connected Google Calendar. Try again after Calendar availability is restored.")
        try:
            async with httpx.AsyncClient(timeout=6, transport=self.transport) as client:
                token = await self.access_token(client, user)
                windows = []
                cursor = window_start
                # Bound each query and use UTC across DST transitions.
                while cursor < window_end:
                    end = min(cursor + timedelta(days=28), window_end)
                    windows.append((cursor, end))
                    cursor = end

                async def fetch_window(start, end):
                    with span("tool", "Google Calendar FreeBusy", calendars=len(calendars)) as details:
                        response = await client.post(FREEBUSY_URL, headers={"Authorization": f"Bearer {token}"}, json={
                            "timeMin": start.astimezone(timezone.utc).isoformat(),
                            "timeMax": end.astimezone(timezone.utc).isoformat(),
                            "timeZone": str(window_start.tzinfo), "items": [{"id": value} for value in calendars],
                        })
                        details["http_status"] = response.status_code
                        response.raise_for_status()
                        results = response.json()["calendars"]
                        if not isinstance(results, dict) or any(
                            not isinstance(results.get(value), dict) or results[value].get("errors")
                            or not isinstance(results[value].get("busy"), list)
                            for value in calendars
                        ):
                            raise CalendarUnavailable("Google Calendar returned incomplete availability. Try again or reconnect Calendar availability.")
                        blocks = [Interval.model_validate(entry) for value in calendars for entry in results[value]["busy"]]
                        details["busy_blocks"] = len(blocks)
                        return blocks

                blocks = []
                for layer in await asyncio.gather(*(fetch_window(*window) for window in windows), return_exceptions=True):
                    if isinstance(layer, BaseException):
                        raise layer
                    blocks.extend(layer)
                unique = {(block.start, block.end): block for block in blocks}
                return sorted(unique.values(), key=lambda block: (block.start, block.end))
        except (httpx.HTTPError, ValueError, TypeError, KeyError, InvalidToken):
            raise CalendarUnavailable("Google Calendar availability could not be checked. Try again or reconnect Calendar availability.") from None


def schedule_event_preview(user, plan, directory_rows=None):
    events = section_events(user, plan.recommended.candidate.sections, directory_rows)
    digest = sha256(json.dumps(events, sort_keys=True).encode()).hexdigest()
    return events, digest


def section_events(user, sections, directory_rows=None):
    location_by_meeting = {}
    if directory_rows and sections:
        term = sections[0].id.partition(":")[0]
        updated = merge_directory(sections, directory_rows, term, meetings_for)
        for section in updated:
            for meeting in section.meetings or []:
                if meeting.location:
                    location_by_meeting[section.id, meeting.start, meeting.end] = meeting.location
    events = []
    for section in sections:
        for meeting in section.meetings or []:
            key = f"{user}:{section.id}:{meeting.start.isoformat()}"
            event = {
                "id": sha256(key.encode()).hexdigest(),
                "summary": f"{section.course_id} · {section.title}",
                "start": {"dateTime": meeting.start.isoformat()},
                "end": {"dateTime": meeting.end.isoformat()},
            }
            if section.instructor:
                event["description"] = f"Instructor: {section.instructor}"
            location = meeting.location or location_by_meeting.get((section.id, meeting.start, meeting.end))
            if location:
                event["location"] = location
            events.append(event)
    return events


def schedule_event_part(events, part):
    midpoint = (len(events) + 1) // 2
    return events[:midpoint] if part == 1 else events[midpoint:]


async def matched_calendar_events(client, token, events):
    """Look up planner meeting IDs without reading titles or descriptions."""
    if not events:
        return {}
    wanted = {event["id"] for event in events}
    matches = {}
    start = min(datetime.fromisoformat(event["start"]["dateTime"]) for event in events)
    end = max(datetime.fromisoformat(event["end"]["dateTime"]) for event in events)
    params = {
        "timeMin": start.astimezone(timezone.utc).isoformat(),
        "timeMax": end.astimezone(timezone.utc).isoformat(),
        "fields": "nextPageToken,items(id,status)", "showDeleted": "true", "maxResults": 2500,
    }
    seen_pages = set()
    while True:
        response = await client.get(EVENTS_URL, params=params, headers={"Authorization": f"Bearer {token}"})
        response.raise_for_status()
        page = response.json()
        matches.update((event["id"], event.get("status", "confirmed"))
                       for event in page.get("items", []) if event.get("id") in wanted)
        next_page = page.get("nextPageToken")
        if not next_page or wanted <= matches.keys():
            return matches
        if next_page in seen_pages:
            raise CalendarUnavailable("Google Calendar returned a repeated page.")
        seen_pages.add(next_page)
        params["pageToken"] = next_page


async def inspect_schedule_events(service, user, events):
    async with httpx.AsyncClient(timeout=8, transport=service.transport) as client, asyncio.timeout(15):
        token = await service.access_token(client, user)
        return await matched_calendar_events(client, token, events)


RATE_LIMIT_REASONS = {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded", "calendarUsageLimitsExceeded"}


def calendar_rate_limited(reply):
    if reply is None:
        return False
    if reply.status_code == 429:
        return True
    if reply.status_code != 403:
        return False
    try:
        errors = reply.json()["error"]["errors"]
        return any(item.get("reason") in RATE_LIMIT_REASONS for item in errors)
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


async def add_schedule_events(service, user, events, *, missing_only=False):
    async with httpx.AsyncClient(timeout=8, transport=service.transport) as client, asyncio.timeout(100):
        token = await service.access_token(client, user)
        known = await matched_calendar_events(client, token, events) if missing_only else {}
        slots = asyncio.Semaphore(1 if missing_only else 2)
        pace = asyncio.Lock()
        throttled = False
        failure_reasons = Counter()
        next_request = 0.0

        async def send(method, url, **kwargs):
            nonlocal next_request
            for attempt in range(4):
                async with pace:
                    current = asyncio.get_running_loop().time()
                    await asyncio.sleep(max(0, next_request - current))
                    next_request = asyncio.get_running_loop().time() + (1.25 if missing_only else 0.2)
                try:
                    reply = await client.request(method, url, headers={"Authorization": f"Bearer {token}"}, **kwargs)
                except httpx.HTTPError:
                    if attempt == 3:
                        return None
                else:
                    retryable = calendar_rate_limited(reply) or reply.status_code in {500, 502, 503, 504}
                    if not retryable or attempt == 3:
                        return reply
                    retry_after = reply.headers.get("Retry-After", "")
                    if retry_after.isdigit() and int(retry_after) > 8:
                        return reply
                    if retry_after.isdigit():
                        await asyncio.sleep(max(int(retry_after), 2 ** attempt))
                        continue
                await asyncio.sleep(2 ** attempt)

        def failed(reply):
            nonlocal throttled
            if calendar_rate_limited(reply):
                throttled = True
                failure_reasons["rate_limit"] += 1
            else:
                failure_reasons[f"http_{reply.status_code}" if reply is not None else "network"] += 1
            return "failed"

        async def update_existing(event):
            if not missing_only and not (event.get("description") or event.get("location")):
                return "already_added"
            current = await send("GET", f"{EVENTS_URL}/{event['id']}")
            if current is None or not current.is_success:
                return failed(current)
            existing = current.json()
            if existing.get("status") == "cancelled":
                return "kept_removed"
            if missing_only:
                return "already_added"
            changes = {}
            instructor = event.get("description")
            description = existing.get("description") or ""
            if instructor and instructor not in description:
                changes["description"] = "\n".join(filter(None, (description, instructor)))
            if event.get("location") and not existing.get("location"):
                changes["location"] = event["location"]
            if changes:
                reply = await send("PATCH", f"{EVENTS_URL}/{event['id']}", json=changes,
                                   params={"sendUpdates": "none"})
                if reply is None or not reply.is_success:
                    return failed(reply)
            return "already_added"

        async def insert(event):
            async with slots:
                state = known.get(event["id"])
                if state == "cancelled":
                    return "kept_removed"
                if state is not None:
                    return "already_added"
                if missing_only and throttled:
                    return "failed"
                # Planner meetings have no guests or external invitations.
                reply = await send("POST", EVENTS_URL, json=event)
                if reply is not None and reply.status_code == 409:
                    return await update_existing(event)
                return "added" if reply is not None and reply.is_success else failed(reply)

        with span("tool", "Insert approved Google Calendar events", event_count=len(events)) as details:
            statuses = await asyncio.gather(*(insert(event) for event in events))
            report = {status: statuses.count(status) for status in ("added", "already_added", "failed")}
            if "kept_removed" in statuses:
                report["kept_removed"] = statuses.count("kept_removed")
            details.update(report, failure_reasons=dict(failure_reasons))
            if missing_only:
                report.update(failed_event_ids=[event["id"] for event, status in zip(events, statuses) if status == "failed"],
                              rate_limited=throttled)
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
