# Kings Tower

A read-only command centre for trading bots, in its own window on a Linux
desktop. A black-glass HQ tower stands on a dark grid and watches every bot.
**The Call** is the first live bot: the NQ overnight-high / overnight-low
first-touch plan. Empty pads read as *Coming Soon*.

Kings Tower reads. It never places, changes or cancels a trade. It never writes
into the King's Call folder: the notebook is opened read-only, and the plan,
update and grade that this app makes are stored under
`~/.local/state/kings-tower/`.

## Quick start

One command, from a fresh clone:

```bash
./install.sh
```

Then open **Kings Tower** from the menu, or run:

```bash
./scripts/kings-tower
```

To try it with no King's Call folder, no network and no setup:

```bash
./scripts/kings-tower --demo
```

`install.sh` checks the system packages, makes `.venv`, writes the config on
first run, adds the menu entry and enables the background clock. The window
needs these packages once. Without them the installer still sets up the clock
and the phone page:

```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-gi \
  python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1
```

There are no Python package downloads: the app uses the standard library and
the system GTK. A normal `pip install .` also works if you prefer it.

## What you see

| Area | What it shows |
|---|---|
| Dashboard | The tower, the pads, today's plan, the ladder, the timeline (9:25 plan, 10:00 update, 4:30 grade) |
| Towers | One card per registered bot. Empty pads say Coming Soon |
| Performance | Record, win rate, simulated P&L, a day-by-day heatmap |
| Journal | Every graded day, newest first |
| About | What the app reads, and what it will not do |

The tape, the record and the plan are separate. If the price feed is offline the
plan and the record still show. If the King's Call folder is missing you get the
sample record, with a banner that says so. Nothing pretends to be live.

## Phone page (view only)

```bash
./scripts/kings-tower share on
```

That writes a 6-digit PIN in the config and prints the address, for example
`http://192.168.1.20:8765/`. Open that on a phone on the same Wi-Fi and enter the
PIN. The page is the same screen, read-only: it accepts no writes and shows no
paths, host names or PIN. The stylesheet and script are behind the same PIN.

`config.example.json` is only a sample. Its PIN says `CHANGE-ME` and is not a
real PIN. The app writes a random one the first time it runs. If an older copy
of that example was used as the real config, change the PIN in
`~/.config/kings-tower/config.json` to a new 6-digit number and restart.

`./scripts/kings-tower share off` turns it off. The address and port live in
`~/.config/kings-tower/config.json` (`share.bind`, `share.port`).

## The daily clock

`install.sh` enables a systemd user service, `kings-tower-clock.service`, that
starts at login and keeps the phone page up. On trading days it runs:

- **9:25** the plan, from the 18:00 to 9:25 overnight range
- **10:00** the update, from the full overnight range and the 9:30 open
- **16:30** the grade, from the session's first touch and the plan's simulated result

Times are America/New_York. Weekends, US market holidays and 13:00 early closes
come from a small computed table in `kings_tower/clock.py`, so there is no data
file to update each year. July 3 and December 24 move to the Friday before when
they fall on a weekend, unless that Friday is already a full holiday.

The computer has to be on for a job to run at that minute. If it was asleep or
you were logged out, the missed jobs run when it wakes, using only the bars
from the original window. A Saturday wake-up still finishes Friday. If it stays
off until Sunday, Friday is left alone, because the price feed no longer has
those bars. `install.sh` asks the system to keep the clock running after you
log out, as long as the computer stays powered on. Sleep still pauses it.

```bash
systemctl --user status kings-tower-clock.service
systemctl --user restart kings-tower-clock.service
./scripts/kings-tower job plan        # run one slot by hand
```

## Where the data comes from

1. **Notebook**: `kings_call.db` in your King's Call folder, opened with SQLite
   `mode=ro`. Tables `plans`, `levels`, `calls` and `journal` are read; nothing is
   written.
2. **Record file**: `seed/kings_call_record.json` in that folder, if the database
   is empty or missing.
3. **Sample record**: built into the app, used when there is no folder.
   `--demo` always uses it.

The folder is found from, in order: `kings_call_home` in the config,
`KINGS_CALL_HOME`, then `~/kings-call-python` or `~/kings-call`. No path is
hard-coded and no user name is assumed. Set it with:

```bash
./scripts/kings-tower folder ~/kings-call-python   # checks the folder, then saves it
./scripts/kings-tower folder                       # shows the folder in use
./scripts/kings-tower folder --clear               # forget it and auto-detect again
./scripts/kings-tower config                       # shows the whole config
```

The `folder` command checks the folder first. It needs `kings_call/engine.py`,
`data/kings_call.db` or `seed/kings_call_record.json` in it. If the folder is
wrong, the command says why and saves nothing. It only reads the folder.

## Add a bot

A bot is a class that returns one pad. Register it in one place and the tower,
the cards, the phone page and the registry all pick it up.

```python
# kings_tower/bots/my_bot.py
from kings_tower.bots import Bot, register
from kings_tower.bots.base import Pad

@register
class MyBot(Bot):
    id = "my_bot"
    name = "My Bot"
    strategy = "What it watches"
    priority = 20

    def snapshot(self, ctx):
        # ctx has: day, now, phase, session, record, tape, day_run, settings
        return Pad(id=self.id, name=self.name, strategy=self.strategy,
                   status="Waiting", signal="—")
```

Then add the module name to `BUILTIN` in `kings_tower/bots/__init__.py`. Pads
beyond the registered bots are filled with *Coming Soon*.

## Tests

No display and no network needed:

```bash
python3 -m unittest discover -s tests -t .
```

The suite covers the plan maths, the grading rules, the calendar, the
read-only notebook reader, the registry, the view model, the HTTP PIN gate and
a source scan that fails if an order route or a notebook write ever appears.

## Layout

```
kings_tower/
  clock.py       session calendar, phases, contract, the three slots
  trade.py       The Call: levels, call, plan, grade (pure functions)
  prices.py      one read-only chart request, offline aware
  record.py      notebook and record file readers (read-only)
  state.py       the tower's own day record
  bots/          the registry, The Call, Coming Soon
  view.py        one view model for the window and the phone
  server.py      the page, the PIN gate, no write routes
  window.py      GTK 3 + WebKit2 shell
  scheduler.py   the daily clock
  web/           index.html, app.css, app.js
tests/           headless tests
scripts/         the launcher
share/           desktop entry and systemd unit templates
```

## Uninstall

```bash
./uninstall.sh          # keeps the config and the day records
./uninstall.sh --purge  # removes them too
```

Your King's Call folder is never touched.

See [CHANGES.md](CHANGES.md) for what is different from the first version, and
why.
