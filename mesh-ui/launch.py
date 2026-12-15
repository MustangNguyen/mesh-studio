"""Run Mesh Studio in its own Chrome window on Linux."""
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
ORIGIN = "http://127.0.0.1:8765"
STATE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "mesh-studio"


def server_ready():
    try:
        with urlopen(ORIGIN + "/health", timeout=1) as response:
            return response.read(32) == b"mesh-studio"
    except (URLError, OSError):
        return False


def stop(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def run(log):
    browser = shutil.which("google-chrome") or shutil.which("chromium")
    if not browser:
        raise RuntimeError("Cần Google Chrome hoặc Chromium để mở Mesh Studio.")

    server = None
    window = None
    try:
        if not server_ready():
            server = subprocess.Popen(
                [sys.executable, str(ROOT / "server.py")], stdout=log, stderr=log,
            )
            deadline = time.monotonic() + 8
            while not server_ready():
                if server.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Không khởi động được Mesh Studio trên cổng 8765.")
                time.sleep(0.1)

        window = subprocess.Popen([
            browser, f"--app={ORIGIN}/", f"--user-data-dir={STATE / 'browser'}",
            "--class=mesh-studio", "--no-first-run", "--no-default-browser-check",
            "--disable-background-mode",
        ], stdout=log, stderr=log)
        while window.poll() is None and server_ready():
            time.sleep(0.35)
        if window.poll():
            raise RuntimeError("Không mở được cửa sổ Mesh Studio.")
    finally:
        stop(window)
        if server is not None:
            try:
                server.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                stop(server)


def main():
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "launch.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        with (STATE / "launch.log").open("w") as log:
            try:
                run(log)
            except (OSError, RuntimeError) as exc:
                print(exc, file=log, flush=True)
                if shutil.which("zenity"):
                    subprocess.run(["zenity", "--error", "--title=Mesh Studio", f"--text={exc}"])


if __name__ == "__main__":
    main()
