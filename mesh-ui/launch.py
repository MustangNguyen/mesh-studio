"""Run Mesh Studio in its own Chrome window on Linux."""
import fcntl
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
ORIGIN = "http://127.0.0.1:8765"
STATE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "mesh-studio"
CHROME_CONFIG = STATE / "chrome-config"


def server_ready():
    try:
        with urlopen(ORIGIN + "/health", timeout=1) as response:
            return response.read(32) == b"mesh-studio"
    except (URLError, OSError):
        return False


def stop_group(process):
    if process is None:
        return

    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        process.wait()
        return

    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        process.poll()
        try:
            os.killpg(process.pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)

    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


def stop_crash_handlers():
    # Crashpad can detach into its own session. Match only our private database.
    database_prefix = os.fsencode(f"--database={CHROME_CONFIG}/")
    for proc in Path("/proc").iterdir():
        if not proc.name.isdecimal():
            continue
        try:
            args = (proc / "cmdline").read_bytes().split(b"\0")
            if args[0].endswith(b"/chrome_crashpad_handler") and any(
                arg.startswith(database_prefix) for arg in args[1:]
            ):
                os.kill(int(proc.name), signal.SIGTERM)
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue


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
                start_new_session=True,
            )
            deadline = time.monotonic() + 8
            while not server_ready():
                if server.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Không khởi động được Mesh Studio trên cổng 8765.")
                time.sleep(0.1)

        window = subprocess.Popen([
            browser, f"--app={ORIGIN}/", f"--user-data-dir={STATE / 'browser'}",
            "--class=mesh-studio", "--no-first-run", "--no-default-browser-check",
            "--disable-background-mode", "--disable-features=Translate",
        ], stdout=log, stderr=log, start_new_session=True,
            env={**os.environ, "CHROME_CONFIG_HOME": str(CHROME_CONFIG)})
        while window.poll() is None and server_ready():
            time.sleep(0.35)
        if window.poll():
            raise RuntimeError("Không mở được cửa sổ Mesh Studio.")
    finally:
        stop_group(window)
        stop_crash_handlers()
        if server is not None:
            try:
                server.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                pass
            stop_group(server)


def main():
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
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
