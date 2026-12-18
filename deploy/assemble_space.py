"""Assemble the Hugging Face Space repository from this project.

    python deploy/assemble_space.py [--out dist/space]

Copies the backend (without tests, venvs or caches), the compact retrieval bundle, and the Space files. Build the
bundle first:  cd backend && uv run python -m app.scripts.build_prod_index
Then `cd dist/space && git init && git lfs track "*.npy" "*.gz" && git add -A && git commit && git push` to the Space.
"""

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = shutil.ignore_patterns(".venv", "__pycache__", "*.pyc", ".mypy_cache", ".ruff_cache", ".pytest_cache", "tests", ".hypothesis")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist" / "space"))
    out = Path(ap.parse_args().out)
    bundle = ROOT / "data" / "prod_index"
    if not (bundle / "index.npy").exists():
        raise SystemExit("data/prod_index is missing: run `cd backend && uv run python -m app.scripts.build_prod_index`")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "backend", out / "backend", ignore=SKIP)
    shutil.copytree(bundle, out / "data" / "prod_index")
    (out / "deploy" / "space").mkdir(parents=True)
    shutil.copy(ROOT / "deploy" / "space" / "start.sh", out / "deploy" / "space" / "start.sh")
    shutil.copy(ROOT / "deploy" / "space" / "Dockerfile", out / "Dockerfile")
    shutil.copy(ROOT / "deploy" / "space" / "README.md", out / "README.md")
    (out / ".gitattributes").write_text("*.npy filter=lfs diff=lfs merge=lfs -text\n*.gz filter=lfs diff=lfs merge=lfs -text\n")
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file()) / 1e6
    print(f"Space repo assembled at {out} ({size:.0f} MB)")


if __name__ == "__main__":
    main()
