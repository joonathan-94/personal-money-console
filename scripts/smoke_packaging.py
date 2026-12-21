from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    entry = repo_root / "scripts" / "smoke_entry.py"
    distpath = repo_root / "smoke_dist"
    workpath = repo_root / "smoke_build"
    specpath = repo_root / "smoke_build"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onedir",
        "--windowed",
        "--name",
        "money-console-smoke",
        "--paths",
        str(repo_root / "src"),
        "--distpath",
        str(distpath),
        "--workpath",
        str(workpath),
        "--specpath",
        str(specpath),
        str(entry),
    ]

    subprocess.run(cmd, check=True, cwd=repo_root)  # noqa: S603
    exe = distpath / "money-console-smoke" / "money-console-smoke.exe"
    print(f"Smoke executable generated at: {exe}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
