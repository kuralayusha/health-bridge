#!/usr/bin/env python3
"""Health data receiver. Standard library only.

POST /v1/health      {type, samples: [...], deleted: [uuid]}   phone -> server
GET  /v1/queue       records waiting to be written to Health   server -> phone
POST /v1/queue/ack   {done: [id]}                              phone confirms

Storage: <data>/<type>/<YYYY-MM>.json  (uuid -> sample, so re-sends are deduplicated).
"""
import fcntl, hmac, json, os, re, threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TYPES = {"steps", "heart_rate", "resting_heart_rate", "active_energy", "body_mass", "sleep", "workout",
         "basal_energy", "exercise_time", "stand_hour", "distance", "vo2max", "hrv", "walking_heart_rate",
         "respiratory_rate", "daylight", "height", "water", "mindful_minutes", "state_of_mind"}
MAX_BODY = 5 * 1024 * 1024
DEFAULT_DATA = Path(__file__).resolve().parent.parent / "data"
LOCK = threading.Lock()


def data_dir():
    return Path(os.environ.get("HEALTH_BRIDGE_DATA", DEFAULT_DATA))


def load(path):
    return json.loads(path.read_text()) if path.exists() else {}


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    os.replace(tmp, path)


def queue_read(root):
    return load(Path(root) / "queue.json").get("items", [])


def queue_change(root, add=None, done=()):
    Path(root).mkdir(parents=True, exist_ok=True)
    # health.py runs as a separate process, so the queue needs a file lock.
    with open(Path(root) / "queue.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        items = [i for i in queue_read(root) if i["id"] not in set(done)]
        if add:
            items.append(add)
        save(Path(root) / "queue.json", {"items": items})


def store(root, body):
    kind, samples, deleted = body["type"], body.get("samples", []), body.get("deleted", [])
    if kind not in TYPES:
        raise ValueError("unknown type")
    months = {}
    for sample in samples:  # validate everything before writing anything
        month = sample["start"][:7]
        if not re.fullmatch(r"\d{4}-\d{2}", month):
            raise ValueError("bad date")
        months.setdefault(month, {})[str(sample["uuid"])] = sample
    deleted = {str(d) for d in deleted}
    folder = Path(root) / kind
    with LOCK:
        folder.mkdir(parents=True, exist_ok=True)
        for month, new in months.items():
            path = folder / f"{month}.json"
            save(path, {**load(path), **new})
        if deleted:
            for path in folder.glob("*.json"):
                data = load(path)
                kept = {k: v for k, v in data.items() if k not in deleted}
                if len(kept) != len(data):
                    save(path, kept)
        status = load(Path(root) / "status.json")
        status[kind] = {"last_received": datetime.now(timezone.utc).isoformat(), "last_batch": len(samples)}
        save(Path(root) / "status.json", status)


def make_server(host, port, token, root):
    class Handler(BaseHTTPRequestHandler):
        timeout = 60

        def reply(self, code, payload=None):
            out = b"" if payload is None else json.dumps(payload).encode()
            self.send_response(code)
            if payload is not None:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def authorized(self):
            given = self.headers.get("Authorization", "").encode()
            return hmac.compare_digest(given, f"Bearer {token}".encode())

        def do_GET(self):
            if self.path != "/v1/queue":
                return self.reply(404)
            if not self.authorized():
                return self.reply(401)
            self.reply(200, {"items": queue_read(root)})

        def do_POST(self):
            if self.path not in ("/v1/health", "/v1/queue/ack"):
                return self.reply(404)
            if not self.authorized():
                return self.reply(401)
            try:
                length = int(self.headers.get("Content-Length", ""))
                if not 0 < length <= MAX_BODY:
                    return self.reply(413)
                body = json.loads(self.rfile.read(length))
                if self.path == "/v1/health":
                    store(root, body)
                else:
                    queue_change(root, done=body["done"])
            except (ValueError, KeyError, TypeError, AttributeError):
                return self.reply(400)
            except OSError:
                return self.reply(500)
            self.reply(200)

        def log_message(self, *args):
            pass  # keep health data and clients out of logs

    return ThreadingHTTPServer((host, port), Handler)


def main():
    os.umask(0o077)  # data files are readable by the owner only
    token_file = os.environ.get("HEALTH_BRIDGE_TOKEN_FILE")
    if not token_file:
        raise SystemExit("set HEALTH_BRIDGE_TOKEN_FILE (see README)")
    token = Path(token_file).read_text().strip()
    if len(token) < 32:
        raise SystemExit("token too short (32 characters minimum)")
    host = os.environ.get("HEALTH_BRIDGE_HOST", "127.0.0.1")
    port = int(os.environ.get("HEALTH_BRIDGE_PORT", "8795"))
    make_server(host, port, token, data_dir()).serve_forever()


if __name__ == "__main__":
    main()
