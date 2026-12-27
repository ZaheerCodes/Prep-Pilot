"""Data exchanged at the student verification and ranking steps."""

from datetime import date, time
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Hours = Annotated[float, Field(gt=0)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class VerifiedTopic(Record):
    name: Name
    marks: float = Field(default=0, ge=0)
    rating: int = Field(ge=1, le=5, strict=True)
    quiz_score: float | None = Field(default=None, ge=0, le=100)
    hours_override: Hours | None = None


class VerifiedCourse(Record):
    name: Name
    exam_date: date
    exam_time: time | None = None
    topics: tuple[VerifiedTopic, ...] = Field(min_length=1)

    @field_validator("topics")
    @classmethod
    def unique_topics(cls, topics: tuple[VerifiedTopic, ...]) -> tuple[VerifiedTopic, ...]:
        if len({topic.name.casefold() for topic in topics}) != len(topics):
            raise ValueError("Each topic must appear only once per course")
        return topics


class RankingRequest(Record):
    as_of: date
    courses: tuple[VerifiedCourse, ...] = Field(min_length=1)

    @field_validator("courses")
    @classmethod
    def unique_courses(cls, courses: tuple[VerifiedCourse, ...]) -> tuple[VerifiedCourse, ...]:
        if len({course.name.casefold() for course in courses}) != len(courses):
            raise ValueError("Each course must appear only once")
        return courses


class RankedTopic(Record):
    course: Name
    topic: Name
    weightage: float
    weakness: float
    days_left: int
    priority: float
    hours: Hours
    reason: str
