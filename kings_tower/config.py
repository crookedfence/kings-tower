"""Settings and file locations.

Every path comes from the XDG base directories or from the environment, so
nothing is tied to a user name. The first run writes a config file with mode
0600, because it holds the phone PIN.
"""

from __future__ import annotations

import ipaddress
import json
import os
import secrets
from dataclasses import dataclass, replace
from pathlib import Path

APP = "kings-tower"
CONFIG_VERSION = 1
DEFAULT_BIND = "0.0.0.0"
DEFAULT_PORT = 8765
DEFAULT_POLL = 30
MIN_PORT, MAX_PORT = 1024, 65535


class ConfigError(ValueError):
    """A setting is not usable."""


# --------------------------------------------------------------------------- paths
def _xdg_dir(variable: str, *fallback: str) -> Path:
    value = os.environ.get(variable, "").strip()
    if value:
        return Path(value).expanduser()
    return Path.home().joinpath(*fallback)


def config_dir() -> Path:
    return _xdg_dir("XDG_CONFIG_HOME", ".config") / APP


def state_dir() -> Path:
    return _xdg_dir("XDG_STATE_HOME", ".local", "state") / APP


def config_path() -> Path:
    override = os.environ.get("KINGS_TOWER_CONFIG", "").strip()
    return Path(override).expanduser() if override else config_dir() / "config.json"


def web_dir() -> Path:
    return Path(__file__).resolve().parent / "web"


# --------------------------------------------------------------------------- settings
@dataclass(frozen=True)
class Share:
    """The view-only phone page."""

    enabled: bool = False
    bind: str = DEFAULT_BIND
    port: int = DEFAULT_PORT
    pin: str = ""

    def to_dict(self) -> dict:
        return {"enabled": self.enabled, "bind": self.bind, "port": self.port, "pin": self.pin}


@dataclass(frozen=True)
class Settings:
    kings_call_home: str = ""
    demo: bool = False
    contract: str = "auto"
    poll_seconds: int = DEFAULT_POLL
    share: Share = Share()

    def to_dict(self) -> dict:
        return {
            "version": CONFIG_VERSION,
            "kings_call_home": self.kings_call_home,
            "demo": self.demo,
            "contract": self.contract,
            "poll_seconds": self.poll_seconds,
            "share": self.share.to_dict(),
        }


def new_pin() -> str:
    return f"{secrets.randbelow(900_000) + 100_000}"


def clean_bind(value: str) -> str:
    """A loopback or private address, or 0.0.0.0 for every interface."""
    text = (value or DEFAULT_BIND).strip() or DEFAULT_BIND
    if text == "0.0.0.0":
        return text
    try:
        address = ipaddress.ip_address(text)
    except ValueError as exc:
        raise ConfigError("Share address must be an address on this computer.") from exc
    if not (address.is_private or address.is_loopback):
        raise ConfigError("Share address must be an address on this computer.")
    return str(address)


def clean_port(value) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"Share port must be a number from {MIN_PORT} to {MAX_PORT}.") from exc
    if not MIN_PORT <= port <= MAX_PORT:
        raise ConfigError(f"Share port must be a number from {MIN_PORT} to {MAX_PORT}.")
    return port


def clean_pin(value) -> str:
    text = str(value or "").strip()
    if not text.isdigit() or not 4 <= len(text) <= 12:
        raise ConfigError("PIN must be 4 to 12 digits.")
    return text


def _share_from(raw) -> Share:
    if not isinstance(raw, dict):
        raw = {}
    share = Share(enabled=bool(raw.get("enabled")))
    try:
        share = replace(share, bind=clean_bind(str(raw.get("bind") or DEFAULT_BIND)))
    except ConfigError:
        share = replace(share, bind=DEFAULT_BIND)
    try:
        share = replace(share, port=clean_port(raw.get("port", DEFAULT_PORT)))
    except ConfigError:
        share = replace(share, port=DEFAULT_PORT)
    try:
        share = replace(share, pin=clean_pin(raw.get("pin")))
    except ConfigError:
        pass
    return share


def from_dict(raw: dict) -> Settings:
    settings = Settings()
    if not isinstance(raw, dict):
        return settings
    home = raw.get("kings_call_home")
    settings = replace(settings, kings_call_home=str(home).strip() if home else "")
    settings = replace(settings, demo=bool(raw.get("demo")))
    contract = str(raw.get("contract") or "auto").strip() or "auto"
    settings = replace(settings, contract=contract)
    try:
        poll = int(raw.get("poll_seconds", DEFAULT_POLL))
    except (TypeError, ValueError):
        poll = DEFAULT_POLL
    settings = replace(settings, poll_seconds=max(5, min(600, poll)))
    return replace(settings, share=_share_from(raw.get("share")))


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.chmod(temp, 0o600)
    temp.replace(path)
    os.chmod(path, 0o600)


def save(settings: Settings, path: Path | None = None) -> Path:
    target = Path(path) if path else config_path()
    _write_private(target, json.dumps(settings.to_dict(), indent=2) + "\n")
    return target


def load(path: Path | None = None, *, create: bool = True) -> Settings:
    """Read the config. A missing or broken file is replaced with defaults.

    A file that parses but has no usable PIN is kept, and a PIN is written
    once so the phone page does not change PIN on every launch. Environment
    overrides apply in memory and are saved only when the file is first created.
    """
    target = Path(path) if path else config_path()
    existed = target.is_file()
    parsed = True
    if existed:
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = {}
            parsed = False
        if not isinstance(raw, dict):
            raw = {}
            parsed = False
        settings = from_dict(raw)
    else:
        settings = Settings()
        parsed = False
    if not settings.share.pin:
        settings = replace(settings, share=replace(settings.share, pin=new_pin()))
        needs_pin_save = True
    else:
        needs_pin_save = False
    if create and existed and (not parsed or needs_pin_save):
        save(settings, target)
    if os.environ.get("KINGS_TOWER_DEMO") == "1":
        settings = replace(settings, demo=True)
    home = os.environ.get("KINGS_CALL_HOME", "").strip()
    if home:
        settings = replace(settings, kings_call_home=home)
    if create and not existed:
        save(settings, target)
    return settings


def set_home(settings: Settings, home: str, path: Path | None = None) -> Settings:
    """Store the King's Call folder, but only after checking that it is one.

    The check reads the folder. It never writes into it.
    """
    from kings_tower import record

    candidate = Path(str(home)).expanduser()
    if not candidate.is_dir():
        raise ConfigError(f"{candidate} is not a folder.")
    if not record.looks_like_kings_call(candidate):
        raise ConfigError(
            f"{candidate} does not look like a King's Call folder. It needs one of: "
            "kings_call/engine.py, data/kings_call.db, seed/kings_call_record.json.")
    updated = replace(settings, kings_call_home=str(candidate))
    save(updated, path)
    return updated


def clear_home(settings: Settings, path: Path | None = None) -> Settings:
    """Forget the saved folder, so the folder is found automatically again."""
    updated = replace(settings, kings_call_home="")
    save(updated, path)
    return updated


def set_share(settings: Settings, *, enabled: bool | None = None, bind: str | None = None,
              port=None, path: Path | None = None) -> Settings:
    """Turn the phone page on or off. Generates the PIN on first use."""
    share = settings.share
    if enabled is not None:
        share = replace(share, enabled=bool(enabled))
    if bind:
        share = replace(share, bind=clean_bind(bind))
    if port not in (None, ""):
        share = replace(share, port=clean_port(port))
    if share.enabled and not share.pin:
        share = replace(share, pin=new_pin())
    updated = replace(settings, share=share)
    save(updated, path)
    return updated
