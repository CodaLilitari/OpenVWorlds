"""Offline entry point. No player worker, session controller or world runtime."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from design_ui import run_standalone


if __name__ == "__main__":
    app = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
    if "--smoke-test" in sys.argv:
        with TemporaryDirectory(prefix="designer-") as temp:
            run_standalone(app, Path(temp), smoke=True)
    else:
        run_standalone(app, app / "Lab saves")
