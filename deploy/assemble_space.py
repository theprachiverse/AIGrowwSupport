"""Assemble the Hugging Face Space repository (free CPU Basic: 2 vCPU / 16 GB RAM, full retrieval quality).

    python deploy/assemble_space.py [--out dist/space]

It reuses the Railway image (deploy/railway/Dockerfile + start.sh): the same container, listening on port 7860.
Copies the backend (without tests, venvs or caches), the compact retrieval bundle, and the Space front matter.
Build the bundle first if it changed:  cd backend && uv run python -m app.scripts.build_prod_index
Then `cd dist/space && git init && git add -A && git commit && git push` to the Space (the .npy/.gz files go through LFS).
"""

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = shutil.ignore_patterns(
    ".venv", "__pycache__", "*.pyc", ".mypy_cache", ".ruff_cache", ".pytest_cache", "tests", ".hypothesis"
)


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
    (out / "deploy" / "railway").mkdir(parents=True)
    shutil.copy(ROOT / "deploy" / "railway" / "start.sh", out / "deploy" / "railway" / "start.sh")
    dockerfile = (ROOT / "deploy" / "railway" / "Dockerfile").read_text(encoding="utf-8")
    dockerfile = dockerfile.replace("EXPOSE 8000", "ENV PORT=7860\nEXPOSE 7860")  # Spaces serve app_port 7860
    (out / "Dockerfile").write_text(dockerfile, encoding="utf-8", newline="\n")
    shutil.copy(ROOT / "deploy" / "hf_space" / "README.md", out / "README.md")
    (out / ".gitattributes").write_text(
        "*.npy filter=lfs diff=lfs merge=lfs -text\n*.gz filter=lfs diff=lfs merge=lfs -text\n*.sh text eol=lf\n",
        encoding="utf-8",
        newline="\n",
    )
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file()) / 1e6
    print(f"Space repo assembled at {out} ({size:.0f} MB)")


if __name__ == "__main__":
    main()
