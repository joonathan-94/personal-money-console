from __future__ import annotations

import sys

from money_console.bootstrap import bootstrap


def main() -> int:
    context = bootstrap()
    status = "OK" if context.diagnostics.available else "UNAVAILABLE"
    print(f"Personal Money Console bootstrap: {status} - {context.diagnostics.message}")
    if context.diagnostics.details:
        print(f"Details: {context.diagnostics.details}")
    if context.engine is not None:
        context.engine.dispose()
    return 0 if context.diagnostics.available else 1


if __name__ == "__main__":
    sys.exit(main())
