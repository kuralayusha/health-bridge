---
name: health-bridge
description: Read the user's Apple Health data from their Health Bridge server and queue new records (weight, height, water, mindful minutes, mood) to be written back. Use when the user asks about steps, sleep, heart rate, workouts or other health data, or asks to log one of the writable records.
---

# Health Bridge

Run commands from the repository root. If the data lives elsewhere, set `HEALTH_BRIDGE_DATA`.
Always go through `server/health.py`; do not edit files in the data folder.

## Reading

```bash
python3 server/health.py status                  # when each type last arrived
python3 server/health.py daily steps --days 7    # one value per day
```

Types: steps, heart_rate, resting_heart_rate, walking_heart_rate, hrv, respiratory_rate,
active_energy, basal_energy, exercise_time, stand_hour, distance, daylight, vo2max,
body_mass, height, sleep, workout, water, mindful_minutes, state_of_mind.

Units: distance m, energy kcal, exercise_time and daylight min, sleep and mindful_minutes min,
heart rates bpm, hrv ms, body_mass kg, height cm, water ml.

- Check `status` first. If the data is stale, say so instead of presenting it as current.
- A missing day means no data was received, not zero.
- Totals take the largest single source per day to avoid iPhone/Watch double counting,
  so they can differ slightly from the Health app.

## Writing

```bash
python3 server/health.py add water 250
python3 server/health.py add body_mass 72.4 --time 2026-01-31T08:15
python3 server/health.py queue
python3 server/health.py cancel <id>
```

| Type | Unit | Range |
|---|---|---|
| body_mass | kg | 20 to 400 |
| height | cm | 50 to 260 |
| water | ml | 1 to 5000 |
| mindful_minutes | minutes (ending at `--time`) | 1 to 240 |
| state_of_mind | -1 very unpleasant to 1 very pleasant (iOS 18+) | -1 to 1 |

Rules:

1. Only add what the user actually reported. Never estimate or invent a value.
2. State type, value and time and get the user's confirmation before `add`.
3. After `add`, say it is **queued**, not saved. It is in Health only once it has left `queue`.
4. No future times. Written records can only be removed in the Health app.

## Privacy

Health data is sensitive. Do not send it to other services or copy it into other files
unless the user asks. Do not give medical diagnoses.
