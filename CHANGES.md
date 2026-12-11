# What changed, and why

This is a new build of Kings Tower, written from scratch after reading the first
version. The product is the same: a dark tower that watches bots, The Call as the
first bot, a phone page with a PIN, and a daily plan, update and grade. The
internals and the interface are not.

## The promise is now enforced, not just written down

The first version said it never wrote into the King's Call folder, but its
background clock called King's Call's own `jobs.morning()` and `jobs.grade()`,
which write plan, call and journal rows into the notebook database. That is a
write to the folder, done every trading day.

Now:

- the notebook is opened with SQLite `mode=ro`; a write cannot land;
- the app never imports the King's Call package;
- plan, update and grade are computed here from read-only prices and stored in
  the tower's own state folder;
- `tests/test_safety.py` scans the source for order routes, notebook writes and
  `kings_call.jobs` imports, so a future edit cannot quietly undo it.

## Smaller, and with no PyPI dependencies

| | First version | This version |
|---|---|---|
| Runtime packages | pywebview, pandas, numpy, yfinance, requests, python-dotenv | none (standard library + system GTK) |
| Window | pywebview wrapper around WebKit | GTK 3 + WebKit2 directly |
| Install | pip installs six packages | one venv, no downloads |
| Price data | pandas DataFrames, two providers, a vendored strategy package | one chart request, plain dataclasses |
| Module count | 13 modules, two nested packages | 10 modules and one small bots package |
| Tests | 10 files, several needing a fixture database | 8 files, all headless, no network |

The vendored copy of the King's Call strategy package is gone. The tower reads
the record; it does not ship a second copy of the strategy code.

## The Call is readable

The first version's plan used fitted coefficients (`m0_fit`, `plan_dists`,
`calibration`) from a model file to build a confidence and an expected range.
That is fine for the research notebook, but it made the tower's own numbers hard
to check, and the tower could only reproduce them by importing King's Call.

Here the rules are plain arithmetic in `kings_tower/trade.py`:

- the call leans toward the overnight level price is closer to;
- "confidence" is the closeness share (0.5 to 1.0), and it is labelled as a
  ratio, not a probability;
- the stop is 30% of the overnight range, at least 20 points, rounded to a tick;
- the target is one tick inside the called level;
- size is 3, 2 or 1 MNQ while the risk fits $1,000, otherwise stand aside;
- a level under 10 points away, or an open already past it, skips the trade.

Every rule is covered by a test, and any of them is one constant to change.

## One view, two screens

The first version had a browser page for the window and a nearly identical
server page for the phone, plus a separate settings surface. Here `view.py`
builds one dictionary, `server.py` serves it, and the same HTML, CSS and JS draw
it in the GTK window and on the phone. The public copy drops the PIN, the bind
address and every path.

## Honest states

- Offline tape: the tape card says offline and why. The plan and record stay.
- Missing notebook: the sample record is used, with a banner that says so.
- No plan for the day: "No plan stored". The app does not invent one.
- Empty pads: *Coming Soon*. They are real pads, not hidden.
- The phone page: 401 with a PIN form, 405 for every write method, a rate limit
  after six wrong PINs, and no absolute paths in the JSON.

## Config and paths

No `/home/...` path and no user name anywhere in the code or the installer. The
config is created on first run at `$XDG_CONFIG_HOME/kings-tower/config.json`
(mode 0600, because it holds the PIN). The day records go to
`$XDG_STATE_HOME/kings-tower/runs/`. The King's Call folder is found from the
config, then `KINGS_CALL_HOME`, then two conventional folder names.

## Interface

The first version had a 3D city with a camera, an orbit control, a room plate
and a replay tour. That was a lot of code and timing to keep alive, and it was
hard to read at a glance.

The new screen is a CSS grid floor with a glass tower per pad, gold light under
live bots, and the plan as a ladder: overnight low, overnight high, last price,
entry and stop ticks. The first version's 3D city is gone; the plan is now a
ladder: overnight low, overnight high, last price, entry and stop ticks.

Numeric information is in rows and cards, with tabular numbers. It is responsive
down to a phone, and the reduced-motion setting is respected.
