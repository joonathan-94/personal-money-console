from __future__ import annotations

import sys
from types import ModuleType

from money_console.presentation.startup import Splash, apply_saved_look, create_application


def _load() -> ModuleType:
    from money_console.presentation import app

    return app


def main() -> int:
    application = create_application()
    apply_saved_look(application)
    splash = Splash()
    # Most of the time to start goes in reading the libraries for the database.
    module = splash.wait_for(_load, "Abriendo la aplicación…")
    return module.run_app(splash=splash)


if __name__ == "__main__":
    sys.exit(main())
