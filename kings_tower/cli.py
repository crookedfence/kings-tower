"""Command line. Read-only: no command places, changes or cancels a trade."""

from __future__ import annotations

import argparse
import datetime as dt
import ipaddress
import sys
import time
from dataclasses import replace

from kings_tower import clock, config, record as records, scheduler, state, view
from kings_tower.server import App


def parse_size(text: str) -> tuple[int, int]:
    try:
        width, height = (int(part) for part in text.lower().split("x", 1))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Size looks like 1440x900.") from exc
    if width < 480 or height < 480:
        raise argparse.ArgumentTypeError("Size must be at least 480x480.")
    return width, height


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--demo", action="store_true", help="Sample record, no network.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kings-tower",
        description="Kings Tower: a read-only trading command centre.",
    )
    _common(parser)
    parser.add_argument("--check", action="store_true", help="Print a status report and exit.")
    parser.add_argument("--size", default="1440x900", help="Window size, widthxheight.")
    parser.add_argument("--version", action="version", version=f"kings-tower {view.VERSION}")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="Serve the view-only page now (foreground).")
    _common(serve)
    serve.add_argument("--host", default="127.0.0.1", help="Listen address.")
    serve.add_argument("--port", type=int, default=8765, help="Listen port.")

    sched = sub.add_parser("scheduler", help="Run the daily clock (plan, update, grade).")
    _common(sched)

    job = sub.add_parser("job", help="Run one job now: plan, update, grade or auto.")
    _common(job)
    job.add_argument("slot", choices=("plan", "update", "grade", "auto"))

    share = sub.add_parser("share", help="Phone page: on, off or status.")
    _common(share)
    share.add_argument("state", choices=("on", "off", "status"), nargs="?", default="status")
    share.add_argument("--bind", default="", help="Listen address, for example 192.168.1.20.")
    share.add_argument("--port", type=int, default=None, help="Listen port.")

    folder = sub.add_parser("folder", help="Set the King's Call folder in the config.")
    _common(folder)
    folder.add_argument("path", nargs="?", default=None,
                        help="Path to the King's Call folder. Leave it out to show the current one.")
    folder.add_argument("--clear", action="store_true",
                        help="Remove the saved folder and go back to auto-detect.")

    conf = sub.add_parser("config", help="Show the config file and its path.")
    _common(conf)
    return parser


def _settings(args) -> config.Settings:
    settings = config.load()
    if getattr(args, "demo", False):
        settings = replace(settings, demo=True)
    return settings


def _query_pin_allowed(host: str) -> bool:
    """The PIN may travel in the address only on this computer."""
    text = (host or "").strip()
    if text.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(text).is_loopback
    except ValueError:
        return False


def _run_job(settings, slot: str) -> int:
    now = clock.now_et()
    if slot == "auto":
        jobs = scheduler.pending_jobs(now)
        if jobs:
            moments = [clock.slot_moment(day, name) + dt.timedelta(minutes=1) for day, name in jobs]
        else:
            jobs = [(now.date(), "plan")]
            moments = [now]
    else:
        jobs = [(now.date(), slot)]
        moments = [now]
    code = 0
    for (day, name), moment in zip(jobs, moments):
        result = scheduler.run_slot(name, settings, now=moment)
        label = name if day == now.date() else f"{day.isoformat()} {name}"
        print(f"{label}: {result.get('note')}")
        code = code or (0 if result.get("ok") else 1)
    return code


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = _settings(args)

    if args.command == "serve":
        app = App(settings, host=args.host, port=args.port,
                  allow_query_pin=_query_pin_allowed(args.host))
        app.start()
        print(f"Kings Tower page: {app.url()}")
        print(f"PIN: {app.pin}")
        print("Read only. Press Ctrl+C to stop.")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            app.stop()
        return 0

    if args.command == "scheduler":
        phone = scheduler.start_phone(settings)
        if phone is not None:
            print(f"Phone page: {phone.url()} (PIN {phone.pin})", flush=True)
        return scheduler.serve(settings, phone=phone)

    if args.command == "job":
        return _run_job(settings, args.slot)

    if args.command == "share":
        if args.state == "status":
            print(f"Share: {'on' if settings.share.enabled else 'off'}")
            print(f"Address: {settings.share.bind}:{settings.share.port}")
            print(f"PIN: {settings.share.pin}")
            print(f"Config: {config.config_path()}")
            return 0
        enabled = args.state == "on"
        try:
            settings = config.set_share(settings, enabled=enabled, bind=args.bind or None,
                                        port=args.port)
        except config.ConfigError as exc:
            print(exc, file=sys.stderr)
            return 2
        if enabled:
            from kings_tower.server import lan_address

            print(f"Share is on: http://{lan_address(settings.share.bind)}:{settings.share.port}/")
            print(f"PIN: {settings.share.pin}")
        else:
            print("Share is off.")
        print("Restart the app or the scheduler to apply this.")
        return 0

    if args.command == "folder":
        if args.clear and args.path:
            print("Give a path or --clear, not both.", file=sys.stderr)
            print("Nothing was saved.", file=sys.stderr)
            return 2
        if args.clear:
            settings = config.clear_home(settings)
            found = records.find_home(settings)
            print("Saved folder removed. Auto-detect is on again.")
            print(f"In use: {found or 'not found (sample record)'}")
            print(f"Config file: {config.config_path()}")
            return 0
        if not args.path:
            found = records.find_home(settings)
            print(f"Config file: {config.config_path()}")
            print(f"Set folder: {settings.kings_call_home or 'not set'}")
            print(f"In use: {found or 'not found (sample record)'}")
            return 0
        try:
            settings = config.set_home(settings, args.path)
        except config.ConfigError as exc:
            print(exc, file=sys.stderr)
            print("Nothing was saved.", file=sys.stderr)
            return 2
        print(f"King's Call folder set to {settings.kings_call_home}")
        print(f"Config file: {config.config_path()}")
        print("Restart the app or the scheduler to apply this.")
        return 0

    if args.command == "config":
        print(f"Config file: {config.config_path()}")
        print(f"State folder: {config.state_dir()}")
        print(f"Notebook: {records.find_home(settings) or 'not found (sample record)'}")
        print()
        print(config.config_path().read_text(encoding="utf-8").strip())
        return 0

    if args.check:
        report = view.build(settings)
        print(view.status_text(report))
        return 0 if report.get("ok") else 1

    from kings_tower.window import run

    try:
        size = parse_size(args.size)
    except argparse.ArgumentTypeError as exc:
        print(exc, file=sys.stderr)
        return 2
    return run(settings, size=size)
