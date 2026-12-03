"""Entrypoint `python -m tools.scorm_exporter`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
