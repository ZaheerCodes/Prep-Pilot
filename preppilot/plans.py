"""Persist proposals, review attempts and explicit student decisions."""
from datetime import date
from typing import Literal

from preppilot.agents import progress as monitor
from preppilot.agents.scheduler import Session

from preppilot.agents.reviewer import review
from preppilot.models import Record
from preppilot.storage import Store, Workspace
from preppilot.workflow.planning import Proposal
from preppilot.workflow.replanning import review_change


class Version(Record):
    id: int
    workspace: int
    proposal: Proposal
    status: Literal["draft", "approved", "rejected", "superseded"]
    comment: str
    decision: Literal["approved", "rejected"] | None = None


class Plans:
    def __init__(self, store: Store):
        self.store = store
        with store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS plans (
                id INTEGER PRIMARY KEY, workspace INTEGER NOT NULL REFERENCES workspaces(id),
                payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft',
                comment TEXT NOT NULL DEFAULT '', created TEXT DEFAULT CURRENT_TIMESTAMP,
                decision TEXT
            )""")
            if not any(column[1] == "decision" for column in db.execute("PRAGMA table_info(plans)")):
                db.execute("ALTER TABLE plans ADD COLUMN decision TEXT")
                db.execute("UPDATE plans SET decision=status WHERE status IN ('approved','rejected')")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_approved ON plans(workspace)
                          WHERE status='approved'""")
            db.execute("""CREATE TABLE IF NOT EXISTS progress (
                version INTEGER REFERENCES plans(id), session TEXT, status TEXT NOT NULL,
                PRIMARY KEY(version, session)
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS plan_inputs (
                workspace INTEGER PRIMARY KEY REFERENCES workspaces(id),
                base INTEGER REFERENCES plans(id), revision INTEGER NOT NULL, payload TEXT NOT NULL
            )""")

    def current(self, key: int):
        return next((v for v in self.history(key) if v.status == "approved"), None)

    def active_work(self, key: int):
        current = self.current(key)
        initial = self.store.load(key)
        return current.proposal.workspace_inputs(initial) if current else initial

    @staticmethod
    def _input_state(db, key):
        active = db.execute("SELECT id FROM plans WHERE workspace=? AND status='approved'",
                            (key,)).fetchone()
        base = active[0] if active else None
        row = db.execute("SELECT base,revision,payload FROM plan_inputs WHERE workspace=?",
                         (key,)).fetchone()
        return (base, row[1], row[2]) if row and row[0] == base else (base, 0, None)

    def inputs(self, key, active, baseline):
        with self.store.connection() as db:
            base, revision, payload = self._input_state(db, key)
        if base != (active.id if active else None):
            raise ValueError("The active plan changed. Reload the workspace.")
        return revision, Workspace.model_validate_json(payload) if payload else baseline

    def save_inputs(self, key, base, revision, work):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if self._input_state(db, key)[:2] != (base, revision):
                raise ValueError("The plan inputs changed. Reload the workspace and try again.")
            db.execute("""INSERT INTO plan_inputs VALUES (?, ?, ?, ?)
                          ON CONFLICT(workspace) DO UPDATE SET
                          base=excluded.base, revision=excluded.revision, payload=excluded.payload""",
                       (key, base, revision + 1, work.model_dump_json()))

    def _check_inputs(self, db, key, proposal):
        base = proposal.change.base if proposal.change else None
        current, revision, _ = self._input_state(db, key)
        if proposal.input_revision is not None and (current, revision) != (base, proposal.input_revision):
            raise ValueError("Saved inputs changed. Generate a new draft.")
        if proposal.input_revision is None and revision:
            raise ValueError("Saved inputs changed. Generate a new draft.")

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
            db.execute("BEGIN IMMEDIATE")
            self._check_inputs(db, key, proposal)
            db.execute("UPDATE plans SET status='superseded' WHERE workspace=? AND status='draft'",
                       (key,))
            return db.execute("INSERT INTO plans(workspace,payload) VALUES (?,?)",
                              (key, proposal.model_dump_json())).lastrowid

    def history(self, key: int) -> list[Version]:
        with self.store.connection() as db:
            rows = db.execute("""SELECT id,payload,status,comment,decision FROM plans
                              WHERE workspace=? ORDER BY id DESC""", (key,)).fetchall()
        return [Version(id=i, workspace=key, proposal=Proposal.model_validate_json(payload),
                        status=status, comment=comment, decision=decision)
                for i, payload, status, comment, decision in rows]

    def decide(self, key: int, version: int, approve: bool, comment: str = "") -> None:
        work = self.store.load(key)
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT payload FROM plans WHERE id=? AND workspace=?
                              AND status='draft'""", (version, key)).fetchone()
            if not row:
                raise ValueError("This draft is no longer current. Refresh the page.")
            if approve:
                proposal = Proposal.model_validate_json(row[0])
                self._check_inputs(db, key, proposal)
                final = proposal.final
                change = proposal.change
                current = db.execute("SELECT id FROM plans WHERE workspace=? AND status='approved'",
                                     (key,)).fetchone()
                if change and (not current or current[0] != change.base):
                    raise ValueError("The approved plan changed. Generate a new draft.")
                if current:
                    marks = monitor.marks(db, current[0])
                    expected = {}
                    if change:
                        expected = {s: "Studied" for s in change.completed}
                        expected.update({s: "Not studied" for s in change.missed})
                    if marks != expected:
                        raise ValueError("Progress changed. Generate a new draft.")
                if not final.draft or not final.report or not final.report.passed:
                    raise ValueError("Only a plan that passed review can be approved.")
                report = (review_change(change, final.draft) if change else
                          review(proposal.workspace_inputs(work), final.draft))
                if not report.passed:
                    raise ValueError("The plan no longer passes review.")
                if change:
                    for block in change.completed:
                        monitor.record(db, version, final.draft, block, "Studied", change.start)
                db.execute("""UPDATE plans SET status='superseded'
                              WHERE workspace=? AND status='approved'""", (key,))
            decision = "approved" if approve else "rejected"
            db.execute("UPDATE plans SET status=?,comment=?,decision=? WHERE id=?",
                       (decision, comment, decision, version))
