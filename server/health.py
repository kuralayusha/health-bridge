#!/usr/bin/env python3
"""Command line access to the bridge data, meant for people and AI agents.

  health.py status                          last time each type was received
  health.py daily TYPE [--days 7]           one value per day
  health.py add TYPE [VALUE] [--time ISO]   queue a record to be written to Health
  health.py queue                           records not yet written by the phone
  health.py cancel ID                       drop a queued record
"""
import argparse, json, os, sys, uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from receiver import TYPES, data_dir, load, queue_change, queue_read

# type -> (unit, minimum, maximum) accepted for writing
WRITABLE = {
    "body_mass": ("kg", 20, 400),
    "height": ("cm", 50, 260),
    "water": ("ml", 1, 5000),
    "mindful_minutes": ("minutes", 1, 240),
    "state_of_mind": ("valence", -1, 1),
}
TOTALS = {"steps", "active_energy", "basal_energy", "exercise_time", "distance", "daylight", "water"}
LATEST = {"body_mass", "height", "vo2max"}
ASLEEP = {1, 3, 4, 5}  # unspecified, core, deep, REM


def parse(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def local(sample, key):
    moment = parse(sample[key])
    try:
        return moment.astimezone(ZoneInfo(sample["tz"]))
    except (KeyError, ValueError, OSError):
        return moment.astimezone()


def minutes(sample):
    return (parse(sample["end"]) - parse(sample["start"])).total_seconds() / 60


def daily(root, kind, days, today=None):
    first = (today or datetime.now().date()) - timedelta(days=days - 1)
    # Files are named by UTC month; look a few days back to cover time zones.
    oldest_month = (first - timedelta(days=3)).strftime("%Y-%m")
    by_day = {}
    for path in sorted((Path(root) / kind).glob("*.json")):
        if path.stem < oldest_month and kind not in LATEST:
            continue
        for sample in load(path).values():
            # A night's sleep belongs to the day you wake up.
            day = local(sample, "end" if kind == "sleep" else "start").date()
            if day >= first:
                by_day.setdefault(day.isoformat(), []).append(sample)
    return {day: reduce_day(kind, samples) for day, samples in sorted(by_day.items())}


def reduce_day(kind, samples):
    if kind in TOTALS or kind in ("sleep", "mindful_minutes"):
        # iPhone and Watch often record the same activity. Adding every sample
        # would count it twice, so total each source and keep the largest.
        per_source = {}
        for s in samples:
            if kind == "sleep":
                amount = minutes(s) if s.get("value") in ASLEEP else 0
            elif kind == "mindful_minutes":
                amount = minutes(s)
            else:
                amount = s["value"]
            source = s.get("source", "")
            per_source[source] = per_source.get(source, 0) + amount
        return round(max(per_source.values()), 2)
    if kind in LATEST:
        return max(samples, key=lambda s: parse(s["start"]))["value"]
    if kind == "stand_hour":
        return len({s["start"] for s in samples if s.get("value") == 0})  # 0 = stood
    if kind == "workout":
        return [{"activity": s.get("activity"), "minutes": round(s.get("duration_s", 0) / 60, 1),
                 "start": s["start"]} for s in sorted(samples, key=lambda s: s["start"])]
    key = "valence" if kind == "state_of_mind" else "value"
    values = [s[key] for s in samples]
    return {"avg": round(sum(values) / len(values), 2), "min": min(values), "max": max(values)}


def make_item(kind, value, time=None, now=None):
    if kind not in WRITABLE:
        raise ValueError(f"not writable: {kind}")
    unit, low, high = WRITABLE[kind]
    if value is None or not low <= value <= high:
        raise ValueError(f"{kind} needs a value between {low} and {high} {unit}")
    now = now or datetime.now(timezone.utc)
    # A time without an offset is read as the server's local time.
    when = parse(time).astimezone(timezone.utc) if time else now
    if when > now:
        raise ValueError("records in the future are not allowed")
    return {"id": str(uuid.uuid4()), "type": kind, "value": value,
            "time": when.strftime("%Y-%m-%dT%H:%M:%SZ")}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    p = sub.add_parser("daily")
    p.add_argument("type", choices=sorted(TYPES))
    p.add_argument("--days", type=int, default=7)
    p = sub.add_parser("add")
    p.add_argument("type", choices=sorted(WRITABLE))
    p.add_argument("value", type=float)
    p.add_argument("--time", help="ISO 8601, e.g. 2026-01-31T08:15 or 2026-01-31T08:15+01:00")
    sub.add_parser("queue")
    p = sub.add_parser("cancel")
    p.add_argument("id")
    args = parser.parse_args(argv)
    os.umask(0o077)
    root = data_dir()

    if args.command == "status":
        out = load(root / "status.json")
    elif args.command == "daily":
        out = daily(root, args.type, args.days)
    elif args.command == "queue":
        out = queue_read(root)
    elif args.command == "cancel":
        queue_change(root, done=[args.id])
        out = queue_read(root)
    else:
        try:
            item = make_item(args.type, args.value, args.time)
        except ValueError as error:
            sys.exit(str(error))
        queue_change(root, add=item)
        out = {"queued": item, "note": "not in Health yet; the phone writes it when the app next wakes"}
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
