"""Run extraction and ranking with an explicit pause for human verification."""
from dataclasses import dataclass, field
from datetime import date
from time import perf_counter
from typing import Callable

from google.genai.errors import ServerError
from httpx import TransportError

from preppilot.agents.priority import rank_topics
from preppilot.agents.reader import Transcript, read_documents
from pydantic import Field, field_validator

from preppilot.models import Name, RankedTopic, RankingRequest, Record
from preppilot.services.documents import SourceText, extract_sources
from preppilot.setup import DailyHours, Setup

MAX_READER_ATTEMPTS = 2


class Step(Record):
    agent: str
    attempt: int
    elapsed_ms: int
    model: str | None
    tokens: int | None
    error: str | None


class PreparedCourse(Record):
    name: Name
    outline: SourceText
    past_papers: tuple[SourceText, ...] = ()


class PreparedSetup(Record):
    """A setup assembled from files that the UI has already read locally."""

    as_of: date
    usual_hours: DailyHours
    overrides: dict[date, DailyHours]
    datesheet: SourceText
    courses: tuple[PreparedCourse, ...] = Field(min_length=1)

    @field_validator("courses")
    @classmethod
    def unique_names(cls, courses):
        if len({course.name.casefold() for course in courses}) != len(courses):
            raise ValueError("Give each course a different name")
        return courses


@dataclass
class Coordinator:
    setup: Setup | PreparedSetup
    sources: list[SourceText] = field(default_factory=list, init=False)
    transcript: Transcript | None = field(default=None, init=False)
    verified: RankingRequest | None = field(default=None, init=False)
    ranking: list[RankedTopic] = field(default_factory=list, init=False)
    steps: list[Step] = field(default_factory=list, init=False)

    def _run(self, agent, action, attempt=1, generate=None):
        before = getattr(generate, "tokens", None)
        start = perf_counter()
        error = None
        try:
            return action()
        except Exception as exc:
            error = type(exc).__name__
            raise
        finally:
            self.steps.append(Step(
                agent=agent, attempt=attempt, error=error,
                elapsed_ms=round((perf_counter() - start) * 1000),
                model=getattr(generate, "model", None),
                tokens=generate.tokens - before if before is not None else None,
            ))

    def prepare(self) -> None:
        if not self.sources:
            if isinstance(self.setup, PreparedSetup):
                self.sources = [self.setup.datesheet]
                for course in self.setup.courses:
                    self.sources.extend((course.outline, *course.past_papers))
            else:
                self.sources = self._run("Document processing", lambda: extract_sources(self.setup))

    def extract(self, generate: Callable[[str], str]) -> Transcript:
        self.prepare()
        if self.transcript is not None:
            return self.transcript
        for attempt in range(1, MAX_READER_ATTEMPTS + 1):
            try:
                self.transcript = self._run(
                    "Document Reader", lambda: read_documents(self.sources, generate),
                    attempt, generate,
                )
                return self.transcript
            except (ValueError, ServerError, TransportError, TimeoutError):
                if attempt == MAX_READER_ATTEMPTS:
                    raise

    def confirm(self, request: RankingRequest) -> list[RankedTopic]:
        if self.transcript is None:
            raise ValueError("Read the documents before confirming the topics.")
        if request.as_of != self.setup.as_of:
            raise ValueError("Use the planning date from setup.")
        if {c.name for c in request.courses} != {c.name for c in self.setup.courses}:
            raise ValueError("The verified courses must match setup.")
        ranking = self._run("Priority Analyst", lambda: rank_topics(request))
        self.verified = request
        self.ranking = ranking
        return ranking

    def update_hours(self, hours: dict[tuple[str, str], float]) -> None:
        if self.verified is None:
            raise ValueError("Confirm the topics before editing hours.")
        changes = dict(hours)
        current = {(row.course, row.topic): row.hours for row in self.ranking}
        data = self.verified.model_dump()
        for course in data["courses"]:
            for topic in course["topics"]:
                key = (course["name"], topic["name"])
                if key in changes:
                    value = changes.pop(key)
                    if value != current[key]:
                        topic["hours_override"] = value
        if changes:
            raise ValueError("Unknown course or topic.")
        self.confirm(RankingRequest.model_validate(data))
