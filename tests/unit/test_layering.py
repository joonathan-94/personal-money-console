from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

import money_console

ROOT = Path(money_console.__file__).parent
FORBIDDEN = {
    "domain": ("money_console.application", "money_console.infrastructure"),
    "application": ("money_console.infrastructure",),
}
ALWAYS_FORBIDDEN = ("money_console.presentation", "sqlalchemy", "PySide6", "httpx")


@pytest.mark.parametrize("layer", FORBIDDEN)
def test_inner_layers_do_not_import_outer_ones(layer: str) -> None:
    for path in (ROOT / layer).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            for name in names:
                assert not name.startswith(FORBIDDEN[layer] + ALWAYS_FORBIDDEN), (path, name)


@pytest.mark.parametrize("package", ["domain", "application", "infrastructure"])
def test_each_layer_can_be_imported_first(package: str) -> None:
    subprocess.run(  # noqa: S603
        [sys.executable, "-c", f"import money_console.{package}"], check=True
    )
