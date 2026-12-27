from datetime import date
from pathlib import Path
import unittest

from pydantic import ValidationError

from preppilot.agents.priority import rank_topics, topic_weights
from preppilot.models import RankingRequest, VerifiedCourse, VerifiedTopic


def make_course(*marks):
    return VerifiedCourse(
        name="OS",
        exam_date=date(2027, 1, 12),
        topics=tuple(
            VerifiedTopic(name=str(i), rating=3, marks=value)
            for i, value in enumerate(marks)
        ),
    )


class PriorityTests(unittest.TestCase):
    def test_example_ranks_across_courses(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "verified.json"
        request = RankingRequest.model_validate_json(path.read_bytes())
        rows = rank_topics(request)
        self.assertEqual([row.topic for row in rows], [
            "Transactions", "Deadlocks", "Scheduling", "Normalization", "Paging"
        ])
        self.assertAlmostEqual(rows[1].priority, 0.24)
        self.assertAlmostEqual(rows[-1].priority, 0.144)
        self.assertEqual(rows[3].hours, 2.5)
        self.assertEqual(rows[1].hours, 4)

    def test_equal_shares_without_marks(self):
        self.assertEqual(topic_weights(make_course(0, 0)), [0.5, 0.5])

    def test_minimum_preserves_total_and_other_ratios(self):
        weights = topic_weights(make_course(0, 1, 100, 200))
        self.assertAlmostEqual(sum(weights), 1)
        self.assertEqual(weights[:2], [0.025, 0.025])
        self.assertAlmostEqual(weights[3] / weights[2], 2)

    def test_quiz_threshold_and_same_day_exam(self):
        course = VerifiedCourse(
            name="OS", exam_date=date(2027, 1, 12),
            topics=tuple(VerifiedTopic(name=str(q), quiz_score=q, rating=5)
                         for q in [60, 0, None]),
        )
        request = RankingRequest(as_of=course.exam_date, courses=(course,))
        rows = rank_topics(request)
        self.assertEqual(rows[0].topic, "0")
        self.assertEqual(rows[0].days_left, 0)
        self.assertAlmostEqual(rows[0].priority, 2)
        self.assertEqual(rows[1].priority, rows[2].priority)
        self.assertEqual(rank_topics(request), rows)

    def test_past_exam(self):
        request = RankingRequest(as_of=date(2027, 1, 13), courses=(make_course(1),))
        with self.assertRaisesRegex(ValueError, "OS exam"):
            rank_topics(request)

    def test_invalid_student_inputs(self):
        for change in [dict(name=" "), dict(rating=0), dict(rating=6),
                       dict(marks=-1), dict(quiz_score=101), dict(hours_override=0)]:
            with self.subTest(change=change), self.assertRaises(ValidationError):
                VerifiedTopic.model_validate({"name": "Paging", "rating": 3, **change})

    def test_duplicate_topics(self):
        with self.assertRaisesRegex(ValidationError, "only once"):
            VerifiedCourse(name="OS", exam_date=date.today(), topics=(
                VerifiedTopic(name="Paging", rating=3),
                VerifiedTopic(name=" paging ", rating=2),
            ))
