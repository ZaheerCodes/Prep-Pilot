"""Google Calendar adapter for the local, single-student Streamlit app."""
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote
from uuid import UUID, uuid4, uuid5

from google.auth.transport.requests import AuthorizedSession
from google_auth_oauthlib.flow import InstalledAppFlow

from preppilot.agents.progress import description
from preppilot.plans import Plans

EVENTS = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"


def connect(client_file: Path):
    """Use installed-app OAuth. Credentials live only in the browser's Streamlit session."""
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), scopes=[SCOPE])
    credentials = flow.run_local_server(
        host="127.0.0.1", port=0, timeout_seconds=120, authorization_prompt_message="",
        success_message="Google Calendar connected. Return to PrepPilot.",
    )
    return AuthorizedSession(credentials)


def namespace(plans: Plans, key: int) -> str:
    # A database-local random ID prevents collisions across installations.
    with plans.store.connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS calendar_links (
                   workspace INTEGER PRIMARY KEY REFERENCES workspaces(id), tag TEXT UNIQUE)""")
        db.execute("INSERT OR IGNORE INTO calendar_links VALUES (?,?)", (key, uuid4().hex))
        return db.execute("SELECT tag FROM calendar_links WHERE workspace=?", (key,)).fetchone()[0]


def events_for(plans: Plans, key: int, version: int, today: date):
    approved = plans.current(key)
    if not approved or approved.id != version:
        raise ValueError("Only the current approved plan can be synced.")
    work = approved.proposal.change.work if approved.proposal.change else plans.store.load(key)
    if work.practice:
        raise ValueError("Practice plans stay on this computer.")
    days = defaultdict(list)
    for block in approved.proposal.final.draft.sessions:
        if block.day >= today:
            days[block.day].append(block)
    tag = namespace(plans, key)
    events = {}
    for day, sessions in sorted(days.items()):
        labels = [description(work, block) for block in sessions]
        text = "\n".join(f"{name} - {s.hours:g} h" for name, s in zip(labels, sessions))
        events[str(day)] = {
            "summary": "PrepPilot | " + ", ".join(labels),
            "description": text,
            "start": {"date": str(day)},
            "end": {"date": str(day + timedelta(days=1))},
            "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 0}]},
            "extendedProperties": {"private": {"prepPilot": tag, "studyDate": str(day)}},
        }
    return tag, events


def _existing(client, tag, today):
    params = {"privateExtendedProperty": f"prepPilot={tag}", "showDeleted": "false"}
    while True:
        response = client.get(EVENTS, params=params, timeout=20)
        response.raise_for_status()
        data = response.json()
        for event in data.get("items", []):
            info = event.get("extendedProperties", {}).get("private", {})
            if info.get("prepPilot") != tag or event.get("status") == "cancelled":
                continue
            day = info.get("studyDate")
            if day and day >= str(today):
                yield day, event
        if not data.get("nextPageToken"):
            break
        params["pageToken"] = data["nextPageToken"]


def sync(client, plans: Plans, key: int, version: int, today: date) -> dict[str, int]:
    """Reconcile only this workspace's entries. Retry safely after an interrupted sync."""
    tag, wanted = events_for(plans, key, version, today)
    existing = {}
    stale = []
    for day, event in _existing(client, tag, today):
        if day not in wanted or day in existing:
            stale.append(event)
        else:
            existing[day] = event
    counts = {"added": 0, "updated": 0, "removed": 0, "unchanged": 0}

    def url(event):
        return f"{EVENTS}/{quote(event['id'], safe='')}"

    def check_current():
        active = plans.current(key)
        if not active or active.id != version:
            raise ValueError("The plan changed. Sync the latest approved version.")

    for day, payload in wanted.items():
        event = existing.get(day)
        if not event:
            # Stable on retries, distinct if a later version restores a removed date.
            event_id = uuid5(UUID(tag), f"{version}/{day}").hex
            check_current()
            client.post(EVENTS, json=dict(payload, id=event_id), timeout=20).raise_for_status()
            counts["added"] += 1
        elif any(event.get(field) != payload[field] for field in
                 ("summary", "description", "start", "end", "reminders")):
            check_current()
            client.patch(url(event), json=payload, timeout=20).raise_for_status()
            counts["updated"] += 1
        else:
            counts["unchanged"] += 1
    # Only prune after all replacement days have been written successfully.
    for event in stale:
        check_current()
        client.delete(url(event), timeout=20).raise_for_status()
        counts["removed"] += 1
    return counts
