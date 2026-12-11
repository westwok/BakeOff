"""Start BakeOff on http://localhost:5000 and open it in the browser.

If BakeOff is already running (e.g. an old window left open), it says so and opens
that one instead of starting a second copy - two copies would both answer on the
same address and the old one could keep serving out-of-date pages.
"""
import os
import socket
import sys
import threading
import webbrowser

PORT = int(os.environ.get("BAKEOFF_PORT", "5000"))
HOST = "127.0.0.1"
ALREADY_RUNNING_EXIT_CODE = 3


def already_running(host=HOST, port=PORT):
    """True if something is already accepting connections on host:port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def main():
    url = f"http://localhost:{PORT}"
    open_browser = "--no-browser" not in sys.argv
    if already_running():
        print()
        print("  BakeOff is ALREADY RUNNING in another window.")
        print()
        print("  Opening that one in your browser. If you wanted to restart it")
        print("  (for example after an update), close the other BakeOff window")
        print("  first, then start BakeOff again.")
        print()
        if open_browser:
            webbrowser.open(url)
        sys.exit(ALREADY_RUNNING_EXIT_CODE)

    from app import create_app

    app = create_app()
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    # localhost only: nothing on your network can reach it
    app.run(host=HOST, port=PORT, debug=False)


if __name__ == "__main__":
    main()
