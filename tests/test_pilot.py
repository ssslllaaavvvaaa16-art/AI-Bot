from datetime import date
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from wellmonitor_bot.collector import Collector
from wellmonitor_bot.delivery import csv_cell
from wellmonitor_bot.journal import connect
from wellmonitor_bot.release import App, window
from wellmonitor_bot.secret_store import read_secret, save_secret
from wellmonitor_bot.setup_wizard import action
from wellmonitor_bot.synthetic import created, sample


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="output-pilot-test-", dir=Path.cwd())
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def app(self, profile):
        app = App(self.root / profile, profile)
        self.addCleanup(app.close)
        return app

    def test_csv_quotes_formula_prefixes(self):
        self.assertEqual(csv_cell(" =1+1"), "' =1+1")
        self.assertEqual(csv_cell("Оператор\nСводка"), "Оператор\nСводка")

    def test_profiles_cannot_share_data_and_test_is_one_source(self):
        demo = self.app("DEMO")
        with self.assertRaises(ValueError):
            demo.save({**demo.config, "mock_max": None})
        app = self.app("TEST")
        self.assertEqual(app.sources, {})
        with self.assertRaises(ValueError):
            app.save({**app.config, "sources": {"-123": "One", "-124": "Two"}})
        with self.assertRaises(ValueError):
            App(app.root, "PRODUCTION")
        prod = self.app("PRODUCTION")
        with self.assertRaises(ValueError):
            prod.save({**prod.config, "mode": "polling"})

    def test_poller_quarantines_missing_body_without_blocking_valid_event(self):
        app = self.app("DEMO")
        chat = next(iter(app.sources))
        row = sample(chat, "synthetic-ok", 1234567)
        bad = sample(chat, "synthetic-bodyless", 1234567)
        bad["body"] = None
        api = Mock(chat_ids={chat})
        api.updates.return_value = ([created(bad), created(row)], 2)
        collector = Collector(api, app.journal, 42, "polling")
        self.assertEqual(collector.poll(0), 1)
        self.assertEqual(app.journal.cursor(42), 2)
        with connect(app.journal.path) as db:
            issue = db.execute("SELECT value FROM runtime WHERE key='max_event_problem'").fetchone()[0]
        self.assertIn("MAX_MISSING_BODY", issue)

    def test_unverified_history_blocks_live_delivery(self):
        app = self.app("TEST")
        app.config = app.save({**app.config, "sources": {"-123": "Synthetic"},
                               "mail_mode": "LIVE", "smtp_host": "smtp.example.invalid"})
        day = date(2026, 12, 1)
        with (patch.object(app, "provider") as provider,
              patch.object(app, "reconcile", return_value={-123: "MAX_HTTP_403"})):
            with self.assertRaisesRegex(RuntimeError, "REPORT_HISTORY_UNVERIFIED"):
                app.report(day, send=True)
            provider.return_value.send.assert_not_called()

    def test_wizard_probes_saved_settings_and_writes_synthetic_eml(self):
        app = self.app("TEST")
        pending = app.save({**app.config, "sources": {"-123": "Synthetic"}})
        api = Mock(chat_ids={-123})
        api.identity.return_value = {"user_id": 42, "name": "Demo"}
        api.history_page.return_value = [sample(-123, "synthetic", 1234567)]
        with patch.object(app, "api", return_value=api) as create_api:
            action(app, "messages", {})
            create_api.assert_called_once_with(pending, probe=True)
        action(app, "eml", {})
        wire = (app.root / "setup-preview.eml").read_bytes()
        self.assertIn(b"wellmonitor-demo.txt", wire)

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_dpapi_does_not_store_plaintext(self):
        app = self.app("TEST")
        synthetic = "synthetic-fixture-token-not-a-credential"
        save_secret(app.root, "MAX_TOKEN", synthetic)
        stored = (app.root / "secrets" / "MAX_TOKEN.dpapi").read_bytes()
        self.assertNotIn(synthetic.encode(), stored)
        self.assertEqual(read_secret(app.root, "MAX_TOKEN"), synthetic)
