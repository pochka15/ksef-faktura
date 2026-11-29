"""The example `config.json`, written on first run so the next steps have something to edit."""

from importlib import resources
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def example_config() -> str:
    """Bundled in the wheel as `workspace/example_config.json`; in a checkout it is `examples/`."""
    bundled = resources.files("workspace") / "example_config.json"
    if bundled.is_file():
        return bundled.read_text(encoding="utf-8")
    return (ROOT / "examples" / "config.example.json").read_text(encoding="utf-8")
