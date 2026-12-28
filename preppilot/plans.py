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
    status: Literal["draft", "approved", "rejected", "superseded", "cleared"]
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
                missed_update_dismissed INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(version, session)
            )""")
            if not any(column[1] == "missed_update_dismissed" for column in db.execute("PRAGMA table_info(progress)")):
                db.execute("ALTER TABLE progress ADD COLUMN missed_update_dismissed INTEGER NOT NULL DEFAULT 0")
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
            raise ValueError("The active schedule changed. Reload the workspace.")
        return revision, Workspace.model_validate_json(payload) if payload else baseline

    def save_inputs(self, key, base, revision, work):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if self._input_state(db, key)[:2] != (base, revision):
                raise ValueError("The schedule inputs changed. Reload the workspace and try again.")
            self._write_inputs(db, key, base, revision + 1, work)

    @staticmethod
    def _write_inputs(db, key, base, revision, work):
        db.execute("""INSERT INTO plan_inputs VALUES (?, ?, ?, ?)
                      ON CONFLICT(workspace) DO UPDATE SET
                      base=excluded.base, revision=excluded.revision, payload=excluded.payload""",
                   (key, base, revision, work.model_dump_json()))

    def clear_datesheet(self, key, base, revision, work):
        pending = work.pending_courses
        if pending is not None:
            pending = tuple(course.model_copy(update={"exam_date": None, "exam_time": None}) for course in pending)
        cleared = work.model_copy(update={
            "sources": tuple(source for source in work.sources if source.role != "datesheet"),
            "pending_exams": {},
            "pending_courses": pending,
            "datesheet_rows": (),
            "exam_links": {},
        })
        self._clear_active(key, base, revision, cleared)

    def clear_empty_schedule(self, key, base, revision, work):
        if work.pending_courses != ():
            raise ValueError("Courses changed. Reopen Update Schedule to review them.")
        self._clear_active(key, base, revision, work)

    def _clear_active(self, key, base, revision, cleared):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if self._input_state(db, key)[:2] != (base, revision):
                raise ValueError("The schedule inputs changed. Reload the workspace and try again.")
            previous = db.execute("SELECT revision FROM plan_inputs WHERE workspace=?", (key,)).fetchone()
            next_revision = max(revision, previous[0] if previous else 0) + 1
            db.execute("""UPDATE plans SET status=CASE status
                              WHEN 'approved' THEN 'cleared' ELSE 'superseded' END
                          WHERE workspace=? AND status IN ('approved', 'draft')""", (key,))
            self._write_inputs(db, key, None, next_revision, cleared)

    def _check_inputs(self, db, key, proposal):
        base = proposal.change.base if proposal.change else None
        current, revision, _ = self._input_state(db, key)
        if proposal.input_revision is not None and (current, revision) != (base, proposal.input_revision):
            raise ValueError("Saved inputs changed. Retry scheduling with the latest inputs.")
        if proposal.input_revision is None and revision:
            raise ValueError("Saved inputs changed. Retry scheduling with the latest inputs.")

    def progress(self, version: int):
        with self.store.connection() as db:
            return monitor.marks(db, version)

    def pending_misses(self, version: int) -> tuple[Session, ...]:
        with self.store.connection() as db:
            rows = db.execute("""SELECT session FROM progress
                                 WHERE version=? AND status='Not studied' AND missed_update_dismissed=0""",
                              (version,))
            return tuple(sorted((Session.model_validate_json(row[0]) for row in rows),
                                key=lambda session: (session.day, session.task, session.kind)))

    def discard_schedule_changes(self, current: Version, revision: int, missed: tuple[Session, ...]):
        work = current.proposal.workspace_inputs(self.store.load(current.workspace))
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            base, saved_revision, payload = self._input_state(db, current.workspace)
            if (base, saved_revision) != (current.id, revision):
                raise ValueError("The schedule inputs changed. Reopen Update Schedule to review them.")
            if payload:
                db.execute("UPDATE plan_inputs SET revision=revision+1,payload=? WHERE workspace=?",
                           (work.model_dump_json(), current.workspace))
            db.execute("""UPDATE plans SET status='rejected',decision='rejected',comment='Changes discarded'
                          WHERE workspace=? AND status='draft'""", (current.workspace,))
            db.executemany("""UPDATE progress SET missed_update_dismissed=1
                              WHERE version=? AND session=? AND status='Not studied'""",
                           [(current.id, session.model_dump_json()) for session in missed])

    def mark(self, version: int, block: Session, status: monitor.Status, today: date):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM plans WHERE id=? AND status='approved'",
                             (version,)).fetchone()
            if not row:
                raise ValueError("Only sessions in the active schedule can be updated.")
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
                    raise ValueError("The active schedule changed. Retry the update.")
                if current:
                    marks = monitor.marks(db, current[0])
                    expected = {}
                    if change:
                        expected = dict(change.retired_marks)
                        expected.update({s: "Studied" for s in change.completed})
                        expected.update({s: "Not studied" for s in change.missed})
                    if marks != expected:
                        raise ValueError("Progress changed. Retry the update.")
                if not final.draft or not final.report or not final.report.passed:
                    raise ValueError("A schedule can activate after it passes review.")
                report = (review_change(change, final.draft) if change else
                          review(proposal.workspace_inputs(work), final.draft))
                if not report.passed:
                    raise ValueError("The schedule no longer passes review.")
                if change:
                    for block in change.completed:
                        monitor.record(db, version, final.draft, block, "Studied", change.start)
                db.execute("""UPDATE plans SET status='superseded'
                              WHERE workspace=? AND status='approved'""", (key,))
            decision = "approved" if approve else "rejected"
            db.execute("UPDATE plans SET status=?,comment=?,decision=? WHERE id=?",
                       (decision, comment, decision, version))
