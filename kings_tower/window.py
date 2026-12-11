"""The desktop window: GTK 3 with a WebKit view of the local page.

The window and the phone page draw the same HTML from the same view model, so
there is one layout to keep good. GTK is imported here and nowhere else, which
keeps the rest of the app testable without a display.
"""

from __future__ import annotations

import sys

from kings_tower import config

INSTALL_HINT = "  sudo apt install -y python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1"


def _gtk():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gdk, GLib, Gtk, WebKit2

    return Gdk, GLib, Gtk, WebKit2


def run(settings, size: tuple[int, int] = (1440, 900)) -> int:
    try:
        Gdk, GLib, Gtk, WebKit2 = _gtk()
    except (ImportError, ValueError) as exc:
        print(f"Kings Tower needs GTK 3 and WebKit2 ({exc}).", file=sys.stderr)
        print("On Debian, Ubuntu or Mint run:", file=sys.stderr)
        print(INSTALL_HINT, file=sys.stderr)
        print("Without them, the phone page still works: kings-tower serve", file=sys.stderr)
        return 1

    from kings_tower.server import App

    app = App(settings, host="127.0.0.1", port=0, allow_query_pin=True)
    app.start()

    window = Gtk.Window(title="Kings Tower")
    window.set_default_size(*size)
    window.set_icon_name("kings-tower")
    window.set_border_width(0)

    colour = Gdk.RGBA()
    colour.parse("#06080d")

    web = WebKit2.WebView()
    web.set_background_color(colour)
    view = web
    window.add(view)
    view.load_uri(app.url(pin=True))

    def refresh() -> bool:
        view.run_javascript("window.towerRefresh && window.towerRefresh();", None, None, None)
        return True

    every = max(5, int(getattr(settings, "poll_seconds", config.DEFAULT_POLL)))
    timer = GLib.timeout_add_seconds(every, refresh)
    window.connect("destroy", Gtk.main_quit)
    window.show_all()
    try:
        Gtk.main()
    except KeyboardInterrupt:
        pass
    finally:
        GLib.source_remove(timer)
        app.stop()
    return 0
