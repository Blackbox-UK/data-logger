"""Environmental data logger daemon package."""
from pathlib import Path

def version() -> str:
    for p in (Path(__file__).resolve().parent.parent / "VERSION", Path("/opt/envlogger/VERSION")):
        if p.exists():
            return p.read_text().strip()
    return "unknown"

__version__ = version()
