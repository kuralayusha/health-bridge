# How I use it, and why

Health Bridge is one piece of my personal AI assistant. This page describes that setup.
Only the bridge is in this repository; the assistant, journal, goals and email parts are not.

## Why

My watch already knows when I slept and how much I moved. I wanted my assistant to know it too,
without typing it in and without handing the data to another service. And when I tell the assistant
something, such as a glass of water or my weight, it should end up in Apple Health.

## The bigger picture

```mermaid
flowchart LR
    me([Me]) -- voice or text --> A[Personal assistant]
    A --> J[(Journal and work log)]
    A --> G[(Goals)]
    W[Watch and iPhone] <--> B[Health Bridge]
    B <--> A
    A -- daily summary mail --> me
```

- **Journal:** I tell the assistant what I did, how I feel and what is planned, and it keeps the log.
- **Goals:** I have a goal that I had the assistant help define. It tracks it every day and reports
  back to me.
- **Health:** the bridge fills in what I would never write down myself, like sleep, steps and workouts.

## My favourite part: the mail waits until I am awake

Every morning I get a mail with a summary of yesterday and what I should do today. A cron job on my
server handles it, but not at a fixed time. Between 10:00 and 16:00 it keeps checking whether I am up:

```mermaid
flowchart TD
    W[Watch records my sleep] --> P[iPhone]
    P -- Health Bridge --> S[Server]
    S --> C{Cron, 10:00 to 16:00:<br/>am I awake?}
    C -- not yet --> C
    C -- yes --> M[Send the mail, once]
    C -- no sign by 16:00 --> M
```

The main signal is the sleep record: once it shows that my night has ended, the mail can go.
If the watch data is not there, the assistant also accepts other signs, such as a wake-up note in the
journal, a message from me, or steps after a long pause. At 16:00 it sends the mail anyway, so a day
is never skipped.

iOS decides when the app may sync in the background, so this is "soon after I wake up",
not "the second I open my eyes".

## Build your own

The repository gives you the two ends you need: `server/health.py` to read and write the data, and
[`skills/health-bridge/SKILL.md`](skills/health-bridge/SKILL.md) to teach your agent the rules.
For a wake-up check, look at today's sleep in your own cron job:

```bash
python3 server/health.py daily sleep --days 1
```

This only tells you that sleep has arrived for today. To decide whether the night is over, compare the
`end` time of the latest sleep sample with the current time.
