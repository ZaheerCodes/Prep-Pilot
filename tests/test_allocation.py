from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from preppilot.agents.priority import rank_topics
from preppilot.agents.reviewer import review
from preppilot.agents.scheduler import Draft, Session
from preppilot.models import RankingRequest
from preppilot.plans import Plans
from preppilot.storage import Store, Workspace
from preppilot.workflow.planning import generate_plan
from preppilot.workflow.replanning import prepare_change


def day(n):
    return date(2027, 1, n)


def workspace(hours, first=2, second=2):
    courses = [dict(name=name, exam_date=day(exam), topics=[
        dict(name=name, rating=3, hours_override=duration)])
        for name, exam, duration in [("A", first, 2), ("B", second, 4)]]
    verified = RankingRequest(as_of=day(1), courses=courses)
    return Workspace(verified=verified, ranking=rank_topics(verified), papers=(), steps=(),
                     usual_hours=hours, overrides={})


def study(draft, task):
    return sum(b.hours for b in draft.sessions if b.task == task and b.kind == "study")


class AllocationTests(unittest.TestCase):
    def test_proportional_and_persisted(self):
        work = workspace(4.5)
        proposal = generate_plan(work, self.fail)
        report = proposal.final.report
        self.assertTrue(report.passed)
        self.assertTrue(report.warnings)
        self.assertEqual(len(proposal.rounds), 1)
        self.assertEqual(study(proposal.final.draft, "T1"), 1.5)
        self.assertEqual(study(proposal.final.draft, "T2"), 3)
        self.assertEqual([r.hours for r in work.ranking], [2, 4])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "plans.db"
            store = Store(path)
            key = store.save(work)
            plans = Plans(store)
            version = plans.save(key, proposal)
            plans.decide(key, version, True)
            self.assertEqual(Plans(Store(path)).current(key).proposal.final.report, report)

    def test_early_exam_cannot_consume_later_capacity(self):
        proposal = generate_plan(workspace(1, 2, 7), self.fail)
        self.assertTrue(proposal.final.report.passed)
        self.assertEqual(study(proposal.final.draft, "T1"), 1)
        self.assertEqual(study(proposal.final.draft, "T2"), 4)

    def test_replan_only_scales_unfinished_work(self):
        work = workspace(3, 3, 3)
        done = Session(day=day(1), task="T1", kind="study", hours=1)
        change = prepare_change(1, work, {done: "Studied"}, day(2))
        result = generate_plan(work, self.fail, change=change).final
        self.assertTrue(result.report.passed)
        self.assertIn(done, result.draft.sessions)
        self.assertAlmostEqual(study(result.draft, "T1"), 1.5)
        self.assertAlmostEqual(study(result.draft, "T2"), 2.5)

    def test_same_day_completed_study_cannot_absorb_unfinished_hours(self):
        work = workspace(4, 5, 5)
        done = Session(day=day(1), task="T2", kind="study", hours=1)
        change = prepare_change(1, work, {done: "Studied"}, day(1))
        response = Draft(sessions=[done.model_copy(update={"hours": 3})])
        proposal = generate_plan(work, lambda _: response.model_dump_json(), change=change)
        self.assertEqual(len(proposal.rounds), 1)
        self.assertTrue(proposal.final.report.passed)
        blocks = [s for s in proposal.final.draft.sessions if s.kind == "study" and s.task == "T2"]
        self.assertEqual([s for s in blocks if s.day == day(1)], [done])
        self.assertEqual(sum(s.hours for s in blocks if s.day > day(1)), 3)

    def test_missed_today_is_not_rebooked_today(self):
        work = workspace(2, 3, 3)
        missed = Session(day=day(1), task="T2", kind="study", hours=2)
        change = prepare_change(1, work, {missed: "Not studied"}, day(1))
        result = generate_plan(work, self.fail, change=change).final
        self.assertTrue(result.report.passed)
        self.assertNotIn(missed, result.draft.sessions)
        self.assertEqual(study(result.draft, "T2"), 2)

    def test_five_topics_share_real_shortage_and_recover_unused_time(self):
        course = dict(name="A", exam_date=day(3), topics=[
            dict(name=str(i), rating=3, hours_override=h) for i, h in enumerate([5,4,3,3,3])])
        verified = RankingRequest(as_of=day(1), courses=[course])
        work = Workspace(verified=verified, ranking=rank_topics(verified), papers=(), steps=(),
                         usual_hours=7, overrides={})
        result = generate_plan(work, self.fail).final
        self.assertTrue(result.report.passed)
        allocations = [study(result.draft, f"T{i}") for i in range(1, 6)]
        self.assertEqual(sum(allocations), 14)
        self.assertTrue(all(s.hours % .25 == 0 for s in result.draft.sessions))
        for actual, hours in zip(allocations, [5, 4, 3, 3, 3]):
            self.assertLess(abs(actual - hours * 14 / 18), .25)
        underfilled = Draft(sessions=[
            Session(day=day(d), task=f"T{i}", kind="study", hours=h)
            for i, (d,h) in enumerate([(1,1),(1,4),(1,3),(2,3),(2,3)], 1)])
        work = work.model_copy(update={"usual_hours": 10})
        for change in (None, prepare_change(1, work, {}, day(1))):
            result = generate_plan(work, lambda _: underfilled.model_dump_json(), change=change).final
            self.assertTrue(result.report.passed)
            self.assertEqual(result.report.covered, 5)
            self.assertEqual(study(result.draft, "T1"), 5)

    def test_soft_goals_do_not_trigger_retry(self):
        draft = Draft(sessions=[Session(day=day(1), task="T1", kind="study", hours=1),
                                Session(day=day(1), task="T1", kind="revision", hours=.1)])
        report = review(workspace(9), draft)
        self.assertTrue(report.passed)
        self.assertEqual(report.omitted, ("B / B",))
        proposal = generate_plan(workspace(9), lambda _: draft.model_dump_json())
        self.assertTrue(proposal.final.report.passed)
        self.assertEqual(len(proposal.rounds), 1)
        for kind in ["revision", "study", "practice"]:
            self.assertTrue(any(kind in w for w in report.warnings))

    def test_quarter_rounding_and_minimum(self):
        for available, expected in [(1, (.5, .5)), (1.49, (.5, .75)),
                                    (4.2, (1.25, 2.75)), (4.25, (1.5, 2.75))]:
            with self.subTest(hours=available):
                result = generate_plan(workspace(available), self.fail).final
                self.assertTrue(result.report.passed)
                self.assertEqual(tuple(study(result.draft, k) for k in ("T1", "T2")), expected)

    def test_too_little_for_all_topics(self):
        result = generate_plan(workspace(.75), self.fail).final
        self.assertTrue(result.report.passed)
        self.assertEqual(result.report.omitted, ("B / B",))
        self.assertEqual(study(result.draft, "T1"), .75)
        self.assertFalse(generate_plan(workspace(.25), self.fail).final.report.passed)

    def test_minimum_respects_earlier_deadline(self):
        result = generate_plan(workspace(.5, 2, 3), self.fail).final
        self.assertTrue(result.report.passed)
        self.assertEqual([study(result.draft, k) for k in ("T1", "T2")], [.5, .5])

    def test_no_capacity_blocks_empty_plan(self):
        result = generate_plan(workspace(0), self.fail).final
        self.assertFalse(result.report.passed)
        self.assertIn("No study hours", result.report.issues[0])
