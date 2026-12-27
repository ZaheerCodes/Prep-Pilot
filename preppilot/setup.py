"""Validated student inputs shared by the browser and research cases."""
from datetime import date
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator

from preppilot.models import Name, Record

FILE_TYPES = ("pdf", "pptx", "jpg", "jpeg", "png")
DailyHours = Annotated[float, Field(strict=True, ge=0, le=24)]


class Document(Record):
    name: Name
    content: bytes = Field(min_length=1, repr=False)

    @field_validator("name")
    @classmethod
    def supported_file(cls, name: str) -> str:
        if Path(name).suffix.lower()[1:] not in FILE_TYPES:
            raise ValueError("Choose a PDF, PPTX, PNG or JPEG file")
        return name


class CourseFiles(Record):
    name: Name
    outline: Document
    past_papers: tuple[Document, ...] = ()


class Setup(Record):
    as_of: date
    usual_hours: DailyHours
    overrides: dict[date, DailyHours] = Field(default_factory=dict)
    datesheet: Document
    courses: tuple[CourseFiles, ...] = Field(min_length=1)

    @field_validator("courses")
    @classmethod
    def unique_names(cls, courses: tuple[CourseFiles, ...]) -> tuple[CourseFiles, ...]:
        if len({course.name.casefold() for course in courses}) != len(courses):
            raise ValueError("Give each course a different name")
        return courses

    def hours_on(self, day: date) -> float:
        return self.overrides.get(day, self.usual_hours)
