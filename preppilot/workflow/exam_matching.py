"""Match datesheet entries to registered course names."""
from collections import Counter
from dataclasses import dataclass
from datetime import date, time
import re
from unicodedata import normalize

from preppilot.agents.reader import ExtractedExam


def name_parts(name: str) -> tuple[str, ...]:
    return tuple(re.findall(r"(?:[^\W_]|[+#&])+", normalize("NFKC", name).casefold()))


def latest_exams(exams: tuple[ExtractedExam, ...]) -> tuple[ExtractedExam, ...]:
    """Keep a single sitting per normalized label if extraction returns duplicates."""
    def date_and_time(exam):
        start = exam.exam_time
        return (exam.exam_date or date.min, start is not None, start.replace(tzinfo=None) if start else time.min)

    latest = {}
    for exam in exams:
        key = name_parts(exam.name) or (exam.name.casefold(),)
        previous = latest.get(key)
        if previous is None or date_and_time(exam) > date_and_time(previous):
            latest[key] = exam
    return tuple(latest.values())


@dataclass
class ExamMatches:
    linked: dict[str, ExtractedExam]
    suggestions: dict[str, ExtractedExam]
    unmatched: tuple[ExtractedExam, ...]


def match_exams(courses, exams, confirmed=None):
    exams = tuple(dict.fromkeys(exams))
    chosen = {name: exam for name, exam in (confirmed or {}).items() if name in courses and exam in exams}
    chosen_exams = Counter(chosen.values())
    linked = {name: exam for name, exam in chosen.items() if chosen_exams[exam] == 1}

    remaining_courses = [name for name in courses if name not in linked]
    remaining_exams = [exam for exam in exams if exam not in linked.values()]
    course_keys = Counter(name_parts(name) for name in remaining_courses)
    exam_keys = Counter(name_parts(exam.name) for exam in remaining_exams)
    exact = {name_parts(exam.name): exam for exam in remaining_exams if exam_keys[name_parts(exam.name)] == 1}
    for name in remaining_courses:
        normalized = name_parts(name)
        if course_keys[normalized] == 1 and normalized in exact:
            linked[name] = exact[normalized]

    remaining_courses = [name for name in courses if name not in linked]
    unmatched = tuple(exam for exam in exams if exam not in linked.values())
    candidates = {}
    for name in remaining_courses:
        full = name_parts(name)
        candidates[name] = []
        for exam in unmatched:
            short = name_parts(exam.name)
            if short and full and short != full and (full[:len(short)] == short or short[:len(full)] == full):
                candidates[name].append(exam)

    demand = Counter(exam for options in candidates.values() for exam in options)
    suggestions = {name: options[0] for name, options in candidates.items()
                   if len(options) == 1 and demand[options[0]] == 1}
    return ExamMatches(linked, suggestions, unmatched)
