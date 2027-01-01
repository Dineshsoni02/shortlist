"""Is scoring fast enough on this machine? Run with `make speed`.

A time depends on the machine and on what else it is doing. So this is a command that names both,
not a test for a shared CI machine. It ends with an error when the budget is missed.
"""

import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from statistics import median

import torch

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.config import get_settings
from app.ranking.engine import load
from ml.data import load_set, read_resume
from ml.evaluate import RESULTS, cross_encoder, squashed

# Chosen in docs/DECISIONS.md, "Speed".
ONE_RESUME_SECONDS = 1.0
HUNDRED_RESUMES_SECONDS = 60.0


def machine() -> str:
    name = platform.processor() or platform.machine()
    if sys.platform == "darwin":
        name = subprocess.run(
            ["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    elif Path("/proc/cpuinfo").exists():
        lines = Path("/proc/cpuinfo").read_text().splitlines()
        name = next((x.split(":")[1].strip() for x in lines if x.startswith("model name")), name)
    return f"{name}, {os.cpu_count()} cores, {torch.get_num_threads()} threads, no GPU used"


def main() -> int:
    settings = get_settings()
    scorer = load(settings.models_dir, settings.scoring_model)
    test = load_set("provisional")
    asks = [r.text for r in test.jobs[0].requirements]
    parts = [[p.text for p in read_resume(t, scorer.pairs.count)] for t in test.texts.values()]
    method = squashed(cross_encoder(scorer))
    method(asks, parts[0])  # the first call is slower
    load_before = os.getloadavg()[0]
    times = []
    cpu = time.process_time()
    for resume in (parts * 2)[:100]:
        started = time.perf_counter()
        method(asks, resume)
        times.append(time.perf_counter() - started)
    cpu = time.process_time() - cpu
    met = median(times) <= ONE_RESUME_SECONDS and sum(times) <= HUNDRED_RESUMES_SECONDS
    text = f"""Machine: {machine()}
Other work on it: load average {load_before:.1f} at the start, {os.getloadavg()[0]:.1f} at the end
Model: {scorer.version}, {len(asks)} requirements
One resume: median {median(times) * 1000:.0f} ms, slowest {max(times) * 1000:.0f} ms
100 resumes: {sum(times):.1f} s, {cpu:.1f} CPU seconds
Budget: {ONE_RESUME_SECONDS:.0f} s for the median, {HUNDRED_RESUMES_SECONDS:.0f} s for 100
Budget on this machine: {"met" if met else "MISSED"}
"""
    print(text)
    (RESULTS / "speed.txt").write_text(text)
    return 0 if met else 1


if __name__ == "__main__":
    sys.exit(main())
