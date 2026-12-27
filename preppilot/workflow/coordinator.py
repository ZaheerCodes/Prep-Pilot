"""Run extraction and ranking with an explicit pause for human verification."""
from dataclasses import dataclass, field
from time import perf_counter
from typing import Callable

from google.genai.errors import ServerError
from httpx import TransportError

from preppilot.agents.priority import rank_topics
from preppilot.agents.reader import Transcript, read_documents
from preppilot.models import RankedTopic, RankingRequest, Record
from preppilot.services.documents import SourceText, extract_sources
from preppilot.setup import Setup

MAX_READER_ATTEMPTS = 2


class Step(Record):
    agent: str
    attempt: int
    elapsed_ms: int
    model: str | None
    tokens: int | None
    error: str | None


@dataclass
class Coordinator:
    setup: Setup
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
