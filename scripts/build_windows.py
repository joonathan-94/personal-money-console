"""Build the Windows application: a folder and a ZIP file, both in dist/.

python scripts/build_windows.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from money_console import __version__

ROOT = Path(__file__).resolve().parents[1]
NAME = "Personal Money Console"
BUILD = ROOT / "build" / "windows"
DIST = ROOT / "dist"
ASSETS = ROOT / "src" / "money_console" / "presentation" / "assets"
# Development tools and libraries that some dependency would drag in without using them.
EXCLUDED = ("tkinter", "pytest", "IPython", "numpy", "PIL", "PySide6.QtQml", "PySide6.QtQuick")
# Parts of Qt that this program never uses: software OpenGL and the Direct2D backend.
UNUSED_FILES = ("opengl32sw.dll", "plugins/platforms/qdirect2d.dll")
TRANSLATION = "qtbase_es.qm"


def _remove_unused_files(qt: Path) -> None:
    """Fail when a file is missing: a new version of Qt may have moved it."""
    for name in UNUSED_FILES:
        (qt / name).unlink()
    translations = qt / "translations"
    if not (translations / TRANSLATION).is_file():
        raise FileNotFoundError(translations / TRANSLATION)
    for file in translations.glob("*.qm"):
        if file.name != TRANSLATION:
            file.unlink()


def _write_version_file(path: Path) -> None:
    numbers = tuple(int(part) for part in __version__.split("."))
    version = (*numbers, 0)
    path.write_text(
        f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={version}, prodvers={version}),
  kids=[
    StringFileInfo([StringTable('0C0A04B0', [
      StringStruct('FileDescription', '{NAME}'),
      StringStruct('FileVersion', '{__version__}'),
      StringStruct('ProductName', '{NAME}'),
      StringStruct('ProductVersion', '{__version__}'),
      StringStruct('OriginalFilename', '{NAME}.exe'),
      StringStruct('LegalCopyright', 'MIT License')])]),
    VarFileInfo([VarStruct('Translation', [0x0C0A, 1200])])
  ]
)
""",
        encoding="utf-8",
    )


def main() -> int:
    if sys.platform != "win32":
        print("The Windows application can only be built on Windows.", file=sys.stderr)
        return 1
    BUILD.mkdir(parents=True, exist_ok=True)
    version_file = BUILD / "version.txt"
    _write_version_file(version_file)
    migrations = BUILD / "alembic"
    shutil.rmtree(migrations, ignore_errors=True)
    shutil.copytree(ROOT / "alembic", migrations, ignore=shutil.ignore_patterns("__pycache__"))

    command = [
        *(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN"),
        *("--onedir", "--windowed", "--name", NAME),
        *("--icon", str(ASSETS / "icon.ico"), "--version-file", str(version_file)),
        *("--paths", str(ROOT / "src")),
        *("--add-data", f"{ASSETS}:money_console/presentation/assets"),
        *("--add-data", f"{migrations}:alembic"),
        # Only the migration scripts import it, and PyInstaller does not analyze them.
        *("--hidden-import", "logging.config"),
        *(argument for module in EXCLUDED for argument in ("--exclude-module", module)),
        *("--distpath", str(DIST), "--workpath", str(BUILD), "--specpath", str(BUILD)),
        str(ROOT / "src" / "money_console" / "__main__.py"),
    ]
    subprocess.run(command, check=True, cwd=ROOT)  # noqa: S603

    application = DIST / NAME
    _remove_unused_files(application / "_internal" / "PySide6")
    shutil.copy2(ROOT / "LICENSE", application / "LICENSE.txt")
    shutil.copy2(ROOT / "scripts" / "LEEME.txt", application / "LEEME.txt")
    archive = shutil.make_archive(
        str(DIST / f"money-console-{__version__}-windows"), "zip", DIST, NAME
    )
    size = sum(file.stat().st_size for file in application.rglob("*") if file.is_file())
    print(f"Folder: {application} ({size / 1e6:.0f} MB)")
    print(f"ZIP: {archive} ({Path(archive).stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
