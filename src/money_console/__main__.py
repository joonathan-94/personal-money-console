from __future__ import annotations

import sys

from money_console.bootstrap import bootstrap
from money_console.presentation.app import run_app


def main() -> int:
    context = bootstrap()
    try:
        return run_app(context)
    finally:
        if context.engine is not None:
            context.engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
