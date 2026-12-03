#!/usr/bin/env python3
"""Start the local exhibition UI on an available loopback port."""
from __future__ import annotations

import webbrowser

from posture_ai.lab.web_ui import make_server


def main() -> int:
    # A fresh port allows repeated launches without colliding with older sessions.
    server = make_server("127.0.0.1", 0)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Posture AI Exhibition: {url}", flush=True)
    print("Close this window or press Ctrl+C to stop the local server.", flush=True)
    try:
        webbrowser.open(url)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
