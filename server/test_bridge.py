import json, tempfile, threading, unittest, urllib.error, urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

from health import daily, make_item
from receiver import make_server, queue_change, store

TOKEN = "t" * 40


def sample(uid, start, end=None, **extra):
    return {"uuid": uid, "start": start, "end": end or start, "tz": "UTC", **extra}


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.server = make_server("127.0.0.1", 0, TOKEN, self.root)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def call(self, path, body=None, token=TOKEN):
        url = f"http://127.0.0.1:{self.server.server_port}{path}"
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(url, data, {"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(request) as response:
                raw = response.read()
                return response.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            return error.code, None

    def test_upload_dedupe_delete(self):
        body = {"type": "heart_rate", "samples": [sample("a", "2026-01-04T05:00:00Z", value=61)]}
        stored = self.root / "heart_rate/2026-01.json"
        self.assertEqual(self.call("/v1/health", body, token="wrong")[0], 401)
        self.assertFalse(stored.exists())
        self.assertEqual(self.call("/v1/health", body)[0], 200)
        self.assertEqual(self.call("/v1/health", body)[0], 200)
        self.assertEqual(list(json.loads(stored.read_text())), ["a"])
        self.assertEqual(self.call("/v1/health", {"type": "heart_rate", "deleted": ["a"]})[0], 200)
        self.assertEqual(json.loads(stored.read_text()), {})

    def test_rejects_bad_input(self):
        for body in ({"type": "../x", "samples": []},
                     {"type": "sleep", "samples": [{"uuid": "b", "start": "../../x"}]},
                     {"type": "sleep", "samples": ["nope"]},
                     []):
            self.assertEqual(self.call("/v1/health", body)[0], 400, body)
        self.assertEqual(self.call("/nope", {})[0], 404)

    def test_queue_round_trip(self):
        item = make_item("water", 250)
        queue_change(self.root, add=item)
        self.assertEqual(self.call("/v1/queue", token="wrong")[0], 401)
        self.assertEqual(self.call("/v1/queue")[1]["items"], [item])
        self.assertEqual(self.call("/v1/queue/ack", {"done": [item["id"]]})[0], 200)
        self.assertEqual(self.call("/v1/queue")[1]["items"], [])


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_steps_are_not_double_counted(self):
        t = "2026-01-04T10:00:00Z"
        store(self.root, {"type": "steps", "samples": [
            sample("a", t, value=100, source="Watch"), sample("b", t, value=50, source="Watch"),
            sample("c", t, value=120, source="iPhone")]})
        self.assertEqual(daily(self.root, "steps", 7, today=date(2026, 1, 5)), {"2026-01-04": 150})

    def test_sleep_counts_on_wake_day_without_awake_time(self):
        store(self.root, {"type": "sleep", "samples": [
            sample("a", "2026-01-03T23:00:00Z", "2026-01-04T06:00:00Z", value=3, source="Watch"),
            sample("b", "2026-01-04T06:00:00Z", "2026-01-04T06:30:00Z", value=2, source="Watch")]})
        self.assertEqual(daily(self.root, "sleep", 7, today=date(2026, 1, 5)), {"2026-01-04": 420})

    def test_write_validation(self):
        now = datetime(2026, 1, 5, tzinfo=timezone.utc)
        self.assertEqual(make_item("body_mass", 70, "2026-01-04T09:00+01:00", now)["time"], "2026-01-04T08:00:00Z")
        for args in (("steps", 10), ("water", 0), ("water", None), ("water", float("nan")),
                     ("height", 180, "2026-01-06T00:00:00Z")):
            with self.assertRaises(ValueError, msg=args):
                make_item(*args, now=now)


if __name__ == "__main__":
    unittest.main()
