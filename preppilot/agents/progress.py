"""Track each approved session separately, including split study days."""
from datetime import date
from typing import Literal

from preppilot.agents.scheduler import Draft, Session, exams, topics
from preppilot.storage import Workspace

Status = Literal["Studied", "Not studied"]


def description(work: Workspace, block: Session) -> str:
    if block.task in exams(work):
        return f"{exams(work)[block.task].name} / Past paper"
    row = topics(work)[block.task]
    return f"{row.course} / {row.topic} ({block.kind})"


def marks(db, version: int) -> dict[Session, Status]:
    rows = db.execute("SELECT session,status FROM progress WHERE version=?", (version,))
    return {Session.model_validate_json(data): status for data, status in rows}


def record(db, version: int, draft: Draft, block: Session, status: Status, today: date):
    if block not in draft.sessions or block.day > today:
        raise ValueError("Select an approved session due today or earlier.")
    if status not in ("Studied", "Not studied"):
        raise ValueError("Select Studied or Not studied.")
    db.execute("""INSERT INTO progress(version,session,status) VALUES (?,?,?)
                  ON CONFLICT(version,session) DO UPDATE SET
                  missed_update_dismissed=CASE WHEN progress.status=excluded.status
                      THEN progress.missed_update_dismissed ELSE 0 END,
                  status=excluded.status""",
               (version, block.model_dump_json(), status))
