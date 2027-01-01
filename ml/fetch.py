"""Download the two pretrained models, at a fixed revision, and check every byte.

    make weights

Official pages: https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2 and
https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2, both Apache-2.0. Only the
safetensors weights and the tokenizer are taken; the same pages also offer pickle files."""

import hashlib
import sys
import urllib.request
from pathlib import Path

MODELS = Path(__file__).resolve().parents[1] / "var/models"
SOURCES = {  # folder: repository, revision, and each file by its sha256
    "cross-encoder": (
        "cross-encoder/ms-marco-MiniLM-L6-v2",
        "233902d25c440f23af6f7d6e94d2946bac0bee0a",
        {
            "821d1aa69520101d6e0737f78a042ae25b19e5cb9160701909d10434f4aeb0ae": "model.safetensors",
            "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66": "tokenizer.json",
        },
    ),
    "bi-encoder": (
        "sentence-transformers/all-MiniLM-L6-v2",
        "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        {
            "53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db": "model.safetensors",
            "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037": "tokenizer.json",
        },
    ),
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    for folder, (repo, revision, files) in SOURCES.items():
        for expected, name in files.items():
            target = MODELS / folder / name
            if target.exists() and digest(target) == expected:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_suffix(".part")
            url = f"https://huggingface.co/{repo}/resolve/{revision}/{name}"
            print(f"downloading {repo} {name}", flush=True)
            urllib.request.urlretrieve(url, part)
            if (found := digest(part)) != expected:
                part.unlink()
                sys.exit(f"{repo} {name}: expected sha256 {expected}, got {found}. Not used.")
            part.rename(target)
    print("models ready in var/models")


if __name__ == "__main__":
    main()
