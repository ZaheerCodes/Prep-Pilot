"""Persist proposals, review attempts and explicit student decisions."""
from datetime import date
from typing import Literal

from preppilot.agents import progress as monitor
from preppilot.agents.scheduler import Session

from preppilot.agents.reviewer import review
from preppilot.models import Record
from preppilot.storage import Store
from preppilot.workflow.planning import Proposal


class Version(Record):
    id: int
    workspace: int
    proposal: Proposal
    status: Literal["draft", "approved", "rejected", "superseded"]
    comment: str


class Plans:
    def __init__(self, store: Store):
        self.store = store
        with store.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS plans (
                id INTEGER PRIMARY KEY, workspace INTEGER NOT NULL REFERENCES workspaces(id),
                payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft',
                comment TEXT NOT NULL DEFAULT '', created TEXT DEFAULT CURRENT_TIMESTAMP
            )""")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_approved ON plans(workspace)
                          WHERE status='approved'""")
            db.execute("""CREATE TABLE IF NOT EXISTS progress (
                version INTEGER REFERENCES plans(id), session TEXT, status TEXT NOT NULL,
                PRIMARY KEY(version, session)
            )""")

    def progress(self, version: int):
        with self.store.connection() as db:
            return monitor.marks(db, version)

    def mark(self, version: int, block: Session, status: monitor.Status, today: date):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM plans WHERE id=? AND status='approved'",
                             (version,)).fetchone()
            if not row:
                raise ValueError("Only the currently approved plan can be updated.")
            monitor.record(db, version, Proposal.model_validate_json(row[0]).final.draft,
                            block, status, today)

    def save(self, key: int, proposal: Proposal) -> int:
        with self.store.connection() as db:
            db.execute("UPDATE plans SET status='superseded' WHERE workspace=? AND status='draft'",
                       (key,))
            return db.execute("INSERT INTO plans(workspace,payload) VALUES (?,?)",
                              (key, proposal.model_dump_json())).lastrowid

    def history(self, key: int) -> list[Version]:
        with self.store.connection() as db:
            rows = db.execute("""SELECT id,payload,status,comment FROM plans
                              WHERE workspace=? ORDER BY id DESC""", (key,)).fetchall()
        return [Version(id=i, workspace=key, proposal=Proposal.model_validate_json(payload),
                        status=status, comment=comment) for i, payload, status, comment in rows]

    def decide(self, key: int, version: int, approve: bool, comment: str = "") -> None:
        work = self.store.load(key)
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT payload FROM plans WHERE id=? AND workspace=?
                              AND status='draft'""", (version, key)).fetchone()
            if not row:
                raise ValueError("This draft is no longer current. Refresh the page.")
            if approve:
                final = Proposal.model_validate_json(row[0]).final
                if not final.draft or not final.report or not final.report.passed or not review(work, final.draft).passed:
                    raise ValueError("Only a plan that passed review can be approved.")
                db.execute("""UPDATE plans SET status='superseded'
                              WHERE workspace=? AND status='approved'""", (key,))
            db.execute("UPDATE plans SET status=?,comment=? WHERE id=?",
                       ("approved" if approve else "rejected", comment, version))
