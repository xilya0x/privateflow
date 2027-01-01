"""Entry point of the installed app: local server plus a small window to open or quit it."""
from __future__ import annotations

import os
import sys
import threading
import time
import urllib.request
import webbrowser

URL = "http://127.0.0.1:8787"

# windowed builds have no console, and uvicorn writes to it
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")


def serving() -> bool:
    try:
        with urllib.request.urlopen(URL, timeout=2) as r:
            return b"PrivateFlow" in r.read()
    except OSError:
        return False


def main() -> int:
    smoke = "--smoke" in sys.argv
    if serving() and not smoke:
        webbrowser.open(URL)
        return 0

    import uvicorn
    from main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8787, log_config=None))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(120):
        if server.started or not thread.is_alive():
            break
        time.sleep(0.5)
    ok = server.started and serving()

    if smoke:
        import tkinter  # noqa: F401  (the window must be bundled)
        server.should_exit = True
        print("smoke ok" if ok else "smoke failed")
        return 0 if ok else 1

    import tkinter as tk

    root = tk.Tk()
    root.title("PrivateFlow")
    root.resizable(False, False)
    icon = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "icon.png")
    if os.path.isfile(icon):
        root.iconphoto(True, tk.PhotoImage(file=icon).subsample(4))
    text = f"Running at {URL}\nClose this window to stop it." if ok else "Could not start. Is port 8787 in use?"
    tk.Label(root, text=text, padx=30, pady=16).pack()
    if ok:
        webbrowser.open(URL)
        tk.Button(root, text="Open in browser", command=lambda: webbrowser.open(URL)).pack(pady=4)
    tk.Button(root, text="Quit", command=root.destroy).pack(pady=(0, 14))
    root.mainloop()
    server.should_exit = True
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
