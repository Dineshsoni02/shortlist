"""S-LOAD-01: 300 made-up resumes through a real API and a real worker.   make load

Called by run.py, which starts both with a database of their own. The texts are those of the two
test sets and the validation set. The step where a person confirms each text is done by this script
here, which is only right because no real person is in the files."""

import os
import platform
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from typing import Any

import httpx
from ml.data import load_set
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen.canvas import Canvas

COUNT = 300
ASKS = [
    "At least 3 years of work in this field",
    "Plans work and keeps to deadlines",
    "Explains things clearly to people outside the team",
    "Keeps exact records",
    "Uses spreadsheets every day",
    "Has led a small team",
]


def pdf(text: str) -> bytes:
    out = BytesIO()
    canvas = Canvas(out, invariant=1)
    y = 800
    for line in text.splitlines():
        for part in simpleSplit(line, "Helvetica", 10, 490) or [""]:
            if y < 50:
                canvas.showPage()
                y = 800
            canvas.setFont("Helvetica", 10)
            canvas.drawString(50, y, part)
            y -= 14
    canvas.save()
    return out.getvalue()


def main() -> None:
    texts = [
        t for name in ("harder", "provisional", "validation") for t in load_set(name).texts.values()
    ]
    files = [pdf(t) for t in texts[:COUNT]]
    http = httpx.Client(
        base_url=os.environ["API_URL"],
        headers={"Origin": os.environ["ALLOWED_ORIGINS"]},
        timeout=60,
    )

    def call(method: str, path: str, **more: Any) -> Any:
        reply = http.request(method, "/api" + path, **more)
        reply.raise_for_status()
        return reply.json()

    user = {"email": os.environ["SEED_USER_EMAIL"], "password": os.environ["SEED_USER_PASSWORD"]}
    http.headers["X-CSRF-Token"] = call("POST", "/auth/login", json=user)["csrf_token"]

    def key() -> dict[str, str]:
        return {"Idempotency-Key": uuid.uuid4().hex}

    job = call("POST", "/jobs", json={"title": "Load", "entitled": True}, headers=key())["id"]
    items = [{"text": a, "must": n < 3, "weight": 2 if n < 3 else 1} for n, a in enumerate(ASKS)]
    call("PUT", f"/jobs/{job}/requirements", json={"items": items})

    times: dict[str, float] = {}

    def timed(name: str, work: Callable[[], Any]) -> Any:
        began = time.monotonic()
        result = work()
        times[name] = time.monotonic() - began
        return result

    def many(work: Callable[[Any], Any], over: list[Any]) -> list[Any]:
        with ThreadPoolExecutor(8) as pool:
            return list(pool.map(work, over))

    def ranking() -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = call("GET", f"/jobs/{job}/ranking")
        return rows

    def until(done: Callable[[], bool]) -> None:
        while not done():
            time.sleep(1)

    def all_read() -> bool:
        after, states = 0, []
        while after is not None:
            page = call("GET", f"/jobs/{job}/resumes?limit=200&after={after}")
            states += [r["status"] for r in page["items"]]
            after = page["next"]
        if "failed" in states:
            raise SystemExit("A file could not be read.")
        return len(states) == COUNT and set(states) == {"succeeded"}

    def all_scored() -> bool:
        return all(r["state"] in ("ranked", "failed") for r in ranking())

    def send(data: bytes) -> str:
        head = key() | {"X-Filename": "resume.pdf"}
        made: str = call("POST", f"/jobs/{job}/resumes", content=data, headers=head)["id"]
        return made

    print(f"{platform.platform()}, load average {os.getloadavg()[0]:.0f}", flush=True)
    started = time.monotonic()
    ids = timed("upload, 8 at a time", lambda: many(send, files))
    timed(
        "read, hide details, extract (rest after upload)",
        lambda: until(all_read),
    )
    timed(
        "confirm by script, 8 at a time",
        lambda: many(lambda i: call("POST", f"/candidates/{i}/confirm", json={"hide": []}), ids),
    )
    timed("score (rest after confirming)", lambda: until(all_scored))
    total = time.monotonic() - started
    rows = timed("open the ranked list once", ranking)
    for name, seconds in times.items():
        print(f"{seconds:8.1f} s  {name}")
    ranked = sum(r["state"] == "ranked" for r in rows)
    print(
        f"{total:8.1f} s  in all; {ranked} of {COUNT} ranked, load average {os.getloadavg()[0]:.0f}"
    )
    slowest = max(list(times)[:4], key=lambda n: times[n])
    print(f"First bottleneck: {slowest}. No paid service was called.")
    if ranked != COUNT:
        raise SystemExit("Not every resume was ranked.")


if __name__ == "__main__":
    main()
