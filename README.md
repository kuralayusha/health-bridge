# Health Bridge

A small two-way bridge between Apple Health and your own server, made so that scripts and
AI agents can work with your health data.

```mermaid
flowchart LR
    W[Apple Watch] --> H[(Apple Health)]
    H <--> A[iOS app]
    A -- new samples --> S[your server]
    S -- queued records --> A
    S <--> C[health.py CLI]
    C <--> AI[AI agent + skill]
```

- **Out of Health:** 20 types (activity, heart, sleep, workouts, body, water, mindfulness, mood),
  uploaded incrementally in the background. Deletions are mirrored.
- **Into Health:** weight, height, water, mindful minutes and mood, queued on the server and
  written by the phone.
- **No third party:** a dependency-free Python server and JSON files you own.
- **In real use:** [How I use it, and why](HOW_I_USE_IT.md).
- **Agent ready:** [`skills/health-bridge/SKILL.md`](skills/health-bridge/SKILL.md) tells an AI agent
  how to read data and add records safely.

## Server

Requires Python 3.9+ on Linux or macOS.

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))" > token && chmod 600 token
HEALTH_BRIDGE_TOKEN_FILE=token HEALTH_BRIDGE_HOST=<private-ip> python3 server/receiver.py
```

| Variable | Default | |
|---|---|---|
| `HEALTH_BRIDGE_TOKEN_FILE` | required | file with a token of 32+ characters |
| `HEALTH_BRIDGE_HOST` | `127.0.0.1` | address to listen on |
| `HEALTH_BRIDGE_PORT` | `8795` | |
| `HEALTH_BRIDGE_DATA` | `./data` | where data is stored |

## iOS app

Needs a Mac with Xcode, a real iPhone (iOS 17+) and a signing team that supports HealthKit.

```bash
brew install xcodegen
cd ios && xcodegen && open HealthBridge.xcodeproj
```

Set your own bundle identifier and team, run on the phone, enter the server URL and token, then tap
**Save and grant access**.

## Command line

```bash
python3 server/health.py daily sleep --days 14
python3 server/health.py add water 250
python3 server/health.py queue
```

## HTTP API

All requests need `Authorization: Bearer <token>`.

| Request | Body |
|---|---|
| `POST /v1/health` | `{"type": "steps", "samples": [...], "deleted": ["uuid"]}` |
| `GET /v1/queue` | returns `{"items": [{"id", "type", "value", "time"}]}` |
| `POST /v1/queue/ack` | `{"done": ["id"]}` |

## Security and privacy

- The server speaks **plain HTTP**. Run it only on an encrypted private network (for example
  Tailscale) or behind an HTTPS reverse proxy. Never expose the port to the internet directly.
- Stored: samples (value, time, time zone, source device name), the write queue and last-received
  times. Files are created readable by their owner only and are **not encrypted**.
- Requests are not logged. One token grants full access.
- If an AI agent reads the data, it reaches that agent's model provider.

## Limitations

- iOS decides when background syncs happen; Health cannot be read while the phone is locked.
- Force-quitting the app can stop background wake-ups.
- The first sync covers the past year.
- Daily totals pick the largest source per day, so they can differ from the Health app.

## Tests

```bash
cd server && python3 -m unittest -v
```

Tests cover the server and CLI. The iOS app has no automated tests.

## License

[MIT](LICENSE)
