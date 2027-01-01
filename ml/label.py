"""Grade resumes by hand, in the browser, on this computer only.

    make label NAME=dinesh            all 15 jobs
    make label NAME=asha SECOND=1     the second labeller: 4 jobs, without seeing other grades

Read docs/LABELLING.md first. Each saved resume is written to disk at once."""

import argparse
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ml.data import RANKING

# 27% of the pairs: one job from four of the five lines of work, chosen before any grading.
SECOND = ("backend-2", "nursing-1", "sales-3", "maintenance-2")
PAGE = (Path(__file__).parent / "label.html").read_text()


class Book:
    """The grades of one person, in one file."""

    def __init__(self, source: Path, file: Path, name: str, only: tuple[str, ...] | None) -> None:
        self.file, self.name, self.lock = file, name, Lock()
        self.labels: dict[str, dict[str, dict[str, int]]] = (
            json.loads(file.read_text())["labels"] if file.exists() else {}
        )
        self.jobs = {
            j["id"]: j
            for j in (json.loads(f.read_text()) for f in sorted((source / "jobs").glob("*.json")))
            if not only or j["id"] in only
        }
        self.resumes = {f.stem: f.read_text() for f in sorted((source / "resumes").glob("*.txt"))}

    def pairs(self) -> list[tuple[str, str]]:
        return [
            (job, resume)
            for job, about in self.jobs.items()
            for resume in self.resumes
            if resume.rsplit("-", 1)[0] == about["family"]
        ]

    def next(self, job: str | None = None, resume: str | None = None) -> dict[str, Any]:
        """The asked pair, or the first one without grades."""
        pairs = self.pairs()
        done = [p for p in pairs if p[1] in self.labels.get(p[0], {})]
        here = (job or "", resume or "")
        if here not in pairs:
            here = next((p for p in pairs if p not in done), pairs[-1])
        at = pairs.index(here)
        return {
            "job": self.jobs[here[0]],
            "resume": here[1],
            "text": self.resumes[here[1]],
            "grades": self.labels.get(here[0], {}).get(here[1], {}),
            "done": len(done),
            "all": len(pairs),
            "before": pairs[at - 1] if at else None,
        }

    def save(self, job: str, resume: str, grades: dict[str, Any]) -> None:
        if (job, resume) not in self.pairs():
            raise ValueError("unknown job or resume")
        wanted = {"overall", *(r["id"] for r in self.jobs[job]["requirements"])}
        if grades.keys() != wanted or any(
            type(g) is not int or not 0 <= g <= 3 for g in grades.values()
        ):
            raise ValueError("every line needs a grade from 0 to 3")
        with self.lock:
            self.labels.setdefault(job, {})[resume] = grades
            self.file.parent.mkdir(parents=True, exist_ok=True)
            part = self.file.with_suffix(".part")
            part.write_text(json.dumps({"labeller": self.name, "labels": self.labels}, indent=1))
            part.rename(self.file)


def handler(book: Book, port: int) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status: int, body: str, kind: str = "application/json") -> None:
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def local(self) -> bool:
            """Another web page must not be able to read or write grades."""
            own = {f"127.0.0.1:{port}", f"localhost:{port}"}
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in own and (
                origin is None or origin.removeprefix("http://") in own
            )

        def do_GET(self) -> None:
            if not self.local():
                self.reply(403, "{}")
            elif self.path == "/":
                self.reply(200, PAGE, "text/html")
            elif match := re.fullmatch(r"/next(?:/([\w-]+)/([\w-]+))?", self.path):
                self.reply(200, json.dumps(book.next(match[1], match[2])))
            else:
                self.reply(404, "{}")

        def do_POST(self) -> None:
            if not self.local():
                self.reply(403, "{}")
                return
            try:
                sent = json.loads(self.rfile.read(min(int(self.headers["Content-Length"]), 10_000)))
                book.save(sent["job"], sent["resume"], sent["grades"])
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                self.reply(422, json.dumps({"problem": str(error)}))
                return
            self.reply(200, json.dumps(book.next()))

        def log_message(self, *_: object) -> None:
            pass

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True, help="your first name, used for the file name")
    parser.add_argument("--second", action="store_true")
    parser.add_argument("--port", type=int, default=8040)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9-]{1,30}", args.name):
        sys.exit("NAME may hold small letters, digits and hyphens.")
    folder = RANKING / "human" / ("second" if args.second else "labels")
    others = [f.name for f in folder.glob("*.json") if f.stem != args.name]
    if others:
        sys.exit(
            f"{folder.name}/ already holds {others[0]}. One person per role; move it away first."
        )
    book = Book(
        RANKING / "provisional",
        folder / f"{args.name}.json",
        args.name,
        SECOND if args.second else None,
    )
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(book, args.port))
    print(f"Open http://127.0.0.1:{args.port}   Ctrl+C stops; every saved resume is kept.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print(f"\nGrades are in {book.file}")


if __name__ == "__main__":
    main()
