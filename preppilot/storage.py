"""Local single-student storage. Each confirmed input snapshot is immutable."""
from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path
import sqlite3

from preppilot.models import RankingRequest, RankedTopic, Record
from preppilot.services.documents import SourceText
from preppilot.setup import DailyHours
from preppilot.workflow.coordinator import Coordinator, Step


class Workspace(Record):
    verified: RankingRequest
    ranking: tuple[RankedTopic, ...]
    usual_hours: DailyHours
    overrides: dict[date, DailyHours]
    papers: tuple[str, ...]
    steps: tuple[Step, ...]
    practice: bool = False
    sources: tuple[SourceText, ...] = ()

    @classmethod
    def from_flow(cls, flow: Coordinator):
        if flow.verified is None:
            raise ValueError("Confirm your topics first.")
        return cls(
            verified=flow.verified, ranking=flow.ranking, steps=flow.steps, sources=flow.sources,
            usual_hours=flow.setup.usual_hours, overrides=flow.setup.overrides,
            papers=[c.name for c in flow.setup.courses if c.past_papers],
        )

    def hours_on(self, day: date) -> float:
        return self.overrides.get(day, self.usual_hours)


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS workspaces (
                id INTEGER PRIMARY KEY, label TEXT NOT NULL, payload TEXT NOT NULL UNIQUE
            )""")

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            yield db

    def save(self, workspace: Workspace) -> int:
        payload = workspace.model_dump_json(exclude={"sources"} if not workspace.sources else None)
        courses = ", ".join(c.name for c in workspace.verified.courses)
        label = ("Practice / " if workspace.practice else "") + f"{workspace.verified.as_of} / {courses}"
        with self.connection() as db:
            db.execute("INSERT OR IGNORE INTO workspaces(label,payload) VALUES (?,?)",
                       (label, payload))
            return db.execute("SELECT id FROM workspaces WHERE payload=?", (payload,)).fetchone()[0]

    def choices(self) -> dict[int, str]:
        with self.connection() as db:
            return dict(db.execute("SELECT id,label FROM workspaces ORDER BY id DESC"))

    def load(self, key: int) -> Workspace:
        with self.connection() as db:
            row = db.execute("SELECT payload FROM workspaces WHERE id=?", (key,)).fetchone()
        if row is None:
            raise KeyError(key)
        return Workspace.model_validate_json(row[0])
