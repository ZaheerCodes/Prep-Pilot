"""Local single-student storage. Each confirmed input snapshot is immutable."""
from contextlib import closing, contextmanager
from datetime import date, time
from pathlib import Path
import sqlite3
from typing import Annotated

from pydantic import Field

from preppilot.agents.reader import ExtractedExam
from preppilot.models import RankingRequest, RankedTopic, Record, VerifiedCourse, VerifiedTopic
from preppilot.services.documents import SourceText
from preppilot.setup import DailyHours
from preppilot.workflow.coordinator import Coordinator, Step


class CourseTopic(VerifiedTopic):
    rating: Annotated[int, Field(ge=1, le=5, strict=True)] | None = None


class CourseEntry(VerifiedCourse):
    exam_date: date | None = None
    topics: tuple[CourseTopic, ...] = ()


class TaskIds(Record):
    courses: dict[str, str]
    topics: dict[str, dict[str, str]]
    next_course: int
    next_topic: int
    outline_names: dict[str, dict[str, str]] = Field(default_factory=dict)


class Workspace(Record):
    verified: RankingRequest
    ranking: tuple[RankedTopic, ...]
    usual_hours: DailyHours
    overrides: dict[date, DailyHours]
    papers: tuple[str, ...]
    steps: tuple[Step, ...]
    practice: bool = False
    sources: tuple[SourceText, ...] = ()
    pending_exams: dict[str, tuple[date | None, time | None]] | None = None
    pending_courses: tuple[CourseEntry, ...] | None = None
    task_ids: TaskIds | None = None
    datesheet_rows: tuple[ExtractedExam, ...] = ()
    exam_links: dict[str, ExtractedExam] = Field(default_factory=dict)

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

    @property
    def datesheet(self) -> SourceText | None:
        return next((source for source in self.sources if source.role == "datesheet"), None)

    @property
    def exam_details(self) -> dict[str, tuple[date | None, time | None]]:
        if self.pending_exams is not None:
            return self.pending_exams
        if self.pending_courses is not None:
            return {course.name: (course.exam_date, course.exam_time) for course in self.pending_courses}
        return {course.name: (course.exam_date, course.exam_time) for course in self.verified.courses}

    @property
    def course_entries(self) -> tuple[CourseEntry, ...]:
        if self.pending_courses is not None:
            return self.pending_courses
        return tuple(CourseEntry.model_validate(course.model_dump()) for course in self.verified.courses)

    def resolved_task_ids(self) -> TaskIds:
        if self.task_ids is not None:
            return self.task_ids
        courses = {course.name: f"P{index}" for index, course in enumerate(self.verified.courses, 1)}
        topics = {name: {} for name in courses}
        for index, topic in enumerate(self.ranking, 1):
            topics[topic.course][topic.topic] = f"T{index}"
        return TaskIds(courses=courses, topics=topics, next_course=len(courses) + 1,
                       next_topic=len(self.ranking) + 1)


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
        exclude = set()
        if not workspace.sources:
            exclude.add("sources")
        if workspace.pending_exams is None:
            exclude.add("pending_exams")
        if workspace.pending_courses is None:
            exclude.add("pending_courses")
        if workspace.task_ids is None:
            exclude.add("task_ids")
        if not workspace.datesheet_rows:
            exclude.add("datesheet_rows")
        if not workspace.exam_links:
            exclude.add("exam_links")
        payload = workspace.model_dump_json(exclude=exclude)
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
