from __future__ import annotations

import sys
import tomllib
from pathlib import Path

from money_console import __version__
from money_console.bootstrap import resolve_alembic_script_location
from money_console.presentation.startup import ICON_FILE

ROOT = Path(__file__).resolve().parents[2]


def test_the_version_is_the_same_everywhere() -> None:
    with (ROOT / "pyproject.toml").open("rb") as handle:
        assert tomllib.load(handle)["project"]["version"] == __version__


def test_the_icon_exists() -> None:
    assert ICON_FILE.is_file()


def test_the_packaged_application_only_uses_its_own_migrations(tmp_path, monkeypatch) -> None:
    (tmp_path / "alembic").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "app"), raising=False)
    assert resolve_alembic_script_location() == tmp_path / "app" / "alembic"
