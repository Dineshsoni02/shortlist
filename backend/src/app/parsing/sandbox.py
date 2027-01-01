"""Run the parser in a separate process and hold it to its limits.

What this achieves on each system is written down in docs/THREAT_MODEL.md."""

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from functools import lru_cache
from pathlib import Path

import psutil
from pydantic import ValidationError

from app.config import Settings
from app.parsing.model import REASONS, Parsed, Refused

SOURCE = Path(__file__).resolve().parents[2]
POLL = 0.02


def _mac_profile() -> str:
    """Seatbelt rules. Apple calls sandbox-exec deprecated, but it still enforces these, and
    the tests check that it does. Later rules win."""
    python = os.path.realpath(sys.executable)
    framework = Path(sys.base_prefix).resolve()
    readable = [Path(sys.prefix).resolve(), SOURCE, framework]
    allow = " ".join(f'(subpath "{p}")' for p in readable)
    # Homebrew's python re-executes this copy of itself inside the framework.
    inner = framework / "Resources/Python.app/Contents/MacOS/Python"
    return (
        "(version 1)(allow default)"
        "(deny network*)(deny file-write*)(deny process-fork)(deny signal (target others))"
        f'(deny process-exec)(allow process-exec (literal "{sys.executable}")'
        f' (literal "{python}") (literal "{inner}"))'
        '(deny file-read-data (subpath "/Users") (subpath "/private/tmp")'
        ' (subpath "/private/var/folders") (subpath "/Volumes"))'
        f"(allow file-read-data {allow})"
    )


@lru_cache
def isolation() -> tuple[str, ...]:
    """The command prefix that cuts the child off, or nothing where the host offers none."""
    if sys.platform == "darwin" and shutil.which("sandbox-exec"):
        return ("/usr/bin/sandbox-exec", "-p", _mac_profile())
    if sys.platform == "linux" and (unshare := shutil.which("unshare")):
        prefix = (unshare, "--user", "--map-current-user", "--net", "--")
        probe = subprocess.run([*prefix, "true"], capture_output=True)  # noqa: S603
        if probe.returncode == 0:
            return prefix
    return ()


def parse(data: bytes, kind: str, settings: Settings) -> Parsed:
    """Raises Refused with a reason if the file cannot be used."""
    limits = (
        settings.parse_cpu_seconds,
        settings.parse_memory_mb,
        settings.parse_max_pages,
        settings.parse_max_chars,
    )
    command = [*isolation(), sys.executable, "-I", "-m", "app.parsing.child", kind]
    child = subprocess.Popen(  # noqa: S603
        [*command, *map(str, limits)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,  # library messages can quote the document
        env={"OPENBLAS_NUM_THREADS": "1", "LANG": "C.UTF-8"},
        cwd="/",
        start_new_session=True,
    )
    assert child.stdin and child.stdout  # noqa: S101
    output: list[bytes] = []
    stdin, stdout = child.stdin, child.stdout

    def feed() -> None:
        try:
            stdin.write(data)
            stdin.close()
        except BrokenPipeError:
            pass

    def collect() -> None:
        output.append(stdout.read(settings.parse_max_output_bytes + 1))

    threads = [threading.Thread(target=feed), threading.Thread(target=collect)]
    for thread in threads:
        thread.start()
    try:
        refusal = _watch(child, threads[1], settings)
    finally:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)
        child.wait()
        for thread in threads:
            thread.join()
        stdout.close()
    if refusal:
        raise Refused(refusal)
    if child.returncode in (-signal.SIGXCPU, -signal.SIGKILL):
        raise Refused("timeout")
    body = output[0]
    if len(body) > settings.parse_max_output_bytes:
        raise Refused("too_much_text")
    return _read_reply(body)


def _watch(child: subprocess.Popen[bytes], reader: threading.Thread, limits: Settings) -> str:
    deadline = time.monotonic() + limits.parse_wall_seconds
    ceiling = limits.parse_memory_mb * 1024 * 1024
    try:
        process = psutil.Process(child.pid)
        while reader.is_alive():
            if time.monotonic() > deadline:
                return "timeout"
            if process.memory_info().rss > ceiling:
                return "memory"
            reader.join(POLL)
    except (psutil.NoSuchProcess, psutil.ZombieProcess):
        reader.join(max(deadline - time.monotonic(), 0))
    try:
        child.wait(2)
    except subprocess.TimeoutExpired:
        return "timeout" if not reader.is_alive() else ""
    return ""


def _read_reply(body: bytes) -> Parsed:
    """The child may have been taken over by the document, so its answer is checked too."""
    try:
        reply = json.loads(body)
        if "refused" in reply:
            code = reply["refused"]
            raise Refused(code if code in REASONS else "crashed")
        return Parsed.model_validate(reply["parsed"])
    except (ValueError, KeyError, TypeError, ValidationError):
        raise Refused("crashed") from None
