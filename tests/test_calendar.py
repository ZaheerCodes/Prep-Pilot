from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
import unittest

from preppilot.agents.scheduler import Draft
from preppilot.plans import Plans
from preppilot.services.calendar import connect, events_for, sync
from preppilot.storage import Store
from preppilot.workflow.planning import generate_plan
from tests.test_planning import feasible, valid


class CalendarTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "calendar.sqlite")
        self.plans = Plans(self.store)
        work = feasible()
        self.work = work.model_copy(update={"overrides": {**work.overrides, date(2027, 1, 11): 5.0}})
        self.key = self.store.save(self.work)
        self.proposal = generate_plan(self.work, lambda _: valid().model_dump_json())
        self.version = self.plans.save(self.key, self.proposal)
        self.client = Mock()
        self.today = date(2027, 1, 7)
        self.client.get.return_value.json.return_value = {"items": []}

    def approve(self):
        self.plans.decide(self.key, self.version, True)
        return events_for(self.plans, self.key, self.version, self.today)[1]

    def run_sync(self):
        return sync(self.client, self.plans, self.key, self.version, self.today)

    def test_drafts_never_contact_google(self):
        with self.assertRaises(ValueError):
            self.run_sync()
        self.assertEqual(self.client.mock_calls, [])
        self.plans.decide(self.key, self.version, False)
        with self.assertRaises(ValueError):
            self.run_sync()
        self.assertEqual(self.client.mock_calls, [])

    def test_all_day_and_repeat(self):
        events = self.approve()
        self.assertEqual(self.run_sync()["added"], len(events))
        self.assertEqual(len(events), 7)
        self.assertNotIn("2027-01-08", events)
        self.assertEqual(events["2027-01-07"]["end"]["date"], "2027-01-08")
        self.assertIn("Paging", events["2027-01-09"]["summary"])
        self.assertIn("Scheduling", events["2027-01-09"]["summary"])
        self.assertTrue(all(len(e["reminders"]["overrides"]) == 1 for e in events.values()))
        items = [call.kwargs["json"] for call in self.client.post.call_args_list]
        self.client.get.return_value.json.return_value = {"items": items}
        self.assertEqual(self.run_sync()["unchanged"], len(events))
        self.assertEqual(self.client.post.call_count, len(events))
        self.client.patch.assert_not_called()
        self.client.delete.assert_not_called()

    def test_replacement_prunes_only_owned_future_entries(self):
        events = self.approve()
        items = [dict(e, id=d) for d, e in events.items()]
        other = dict(items[0], id="other", extendedProperties={"private": {"prepPilot": "other"}})
        self.client.get.return_value.json.side_effect = [
            {"items": items[:2], "nextPageToken": "second"},
            {"items": [*items[2:], other]},
        ]
        # Moving the only block on Jan 12 removes its entry and changes Jan 11.
        moved = Draft(sessions=[s.model_copy(update={"day": date(2027, 1, 11)})
                                if s.day.day == 12 else s for s in valid().sessions])
        version = self.plans.save(self.key, generate_plan(self.work, lambda _: moved.model_dump_json()))
        self.plans.decide(self.key, version, True)
        with self.assertRaises(ValueError):
            self.run_sync()
        self.version = version
        totals = self.run_sync()
        self.assertEqual(totals["removed"], 1)
        self.assertEqual(totals["updated"], 1)
        self.assertTrue(self.client.delete.call_args.args[0].endswith("/2027-01-12"))
        self.assertTrue(self.client.patch.call_args.args[0].endswith("/2027-01-11"))

    def test_failed_insert_does_not_prune(self):
        entry = self.approve()["2027-01-07"]
        self.client.get.return_value.json.return_value = {"items": [dict(entry, id="a"), dict(entry, id="b")]}
        self.client.post.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            self.run_sync()
        self.client.delete.assert_not_called()
        self.client.post.side_effect = None
        self.run_sync()
        calls = self.client.post.call_args_list
        self.assertEqual(calls[0].kwargs["json"]["id"], calls[1].kwargs["json"]["id"])
        self.client.delete.assert_called_once()

    def test_past_events_left_alone(self):
        events = self.approve()
        self.today = date(2027, 1, 16)
        self.client.get.return_value.json.return_value = {"items": list(events.values())}
        self.assertFalse(any(self.run_sync().values()))

    @patch("preppilot.services.calendar.AuthorizedSession")
    @patch("preppilot.services.calendar.InstalledAppFlow")
    def test_local_connection(self, flow, session):
        connect(Path("test-client.json"))
        auth = flow.from_client_secrets_file.return_value
        self.assertEqual(auth.run_local_server.call_args.kwargs["host"], "127.0.0.1")
        session.assert_called_once_with(auth.run_local_server.return_value)

    def test_calendar_panel_requires_explicit_sync(self):
        from streamlit.testing.v1 import AppTest

        self.approve()
        root = Path(__file__).resolve().parents[1]
        client_path = self.store.path.parent / "test-client.json"
        client_path.write_text("{}")
        config = {"GOOGLE_CALENDAR_CLIENT_FILE": str(client_path),
                  "PREPPILOT_DB": str(self.store.path)}
        with patch.dict("os.environ", config), patch("preppilot.ui.calendar.connect",
                                                    return_value=self.client):
            app = AppTest.from_file(str(root / "app.py"), default_timeout=20).run()
            app.button(key="nav_Calendar sync").click().run()
            app.button(key="calendar_schedule").click().run()
            self.assertEqual(app.session_state.schedule_mode, "upcoming")
            self.assertFalse(app.exception)
            self.client.get.assert_not_called()
            app.button(key="back_calendar").click().run()
            next(b for b in app.button if b.label == "Connect Google Calendar").click().run()
            self.assertFalse(app.exception)
            self.client.post.assert_not_called()
            app.button(key=f"sync_{self.version}").click().run()
            self.assertFalse(app.exception)
            self.client.get.assert_called_once()
            self.assertFalse(app.exception)
            next(b for b in app.button if b.label == "Disconnect Calendar").click().run()
            self.client.close.assert_called_once()
