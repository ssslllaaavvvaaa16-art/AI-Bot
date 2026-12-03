import unittest

from wellmonitor_bot.max_api import MaxAPI, MaxError
from wellmonitor_bot.synthetic import MockMAX, serve

class MaxContractTests(unittest.TestCase):
    def setUp(self):
        self.mock = MockMAX({-101: "Фаза 1", -102: "Фаза 2"})
        self.url = f"http://127.0.0.1:{self.enterContext(serve(self.mock.server()))}"
        self.api = MaxAPI("wellmonitor-demo", {-101, -999}, mock_url=self.url)

    def test_auth_permissions_and_scope(self):
        bot = self.api.identity()
        self.assertEqual(bot["user_id"], 42)
        self.assertTrue(self.api.check_chat(-101, 42)["read_all_messages"])
        with self.assertRaises(PermissionError):
            self.api.history_page(-102, 0, 100)
        with self.assertRaises(MaxError) as error:
            self.api.check_chat(-999, 42)
        self.assertEqual(error.exception.status, 403)
        self.assertTrue(all(call[2] == "wellmonitor-demo" and "access_token" not in call[1]
                            for call in self.mock.calls))
        wrong = MaxAPI("invalid", {-101}, mock_url=self.url)
        with self.assertRaises(MaxError) as error:
            wrong.identity()
        self.assertEqual(error.exception.status, 401)

    def test_retry_recovery_and_subscription(self):
        self.mock.failures[:] = [429, 503]
        self.assertEqual(self.api.identity()["user_id"], 42)
        self.assertEqual(len(self.mock.calls), 3)
        url = "https://example.invalid/max/webhook"
        with self.assertRaises(PermissionError):
            self.api.subscribe(url, "mock-secret")
        self.api.subscribe(url, "mock-secret", approved=True)
        self.assertEqual(self.api.subscriptions(), [{"url": url}])

    def test_live_and_mock_origin_gates(self):
        with self.assertRaises(PermissionError):
            MaxAPI("test", {-101})
        with self.assertRaises(ValueError):
            MaxAPI("test", {-101}, mock_url="http://127.0.0.1.evil.invalid:1234")
