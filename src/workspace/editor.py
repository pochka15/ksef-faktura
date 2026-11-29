"""Opens a file for editing and waits until the user is done: the configured command (e.g. `vim`) runs in this
terminal; without one, TextEdit opens and we wait for Enter."""

from __future__ import annotations

import contextlib
import subprocess
from pathlib import Path


def edit(path: Path, editor: str | None = None) -> None:
    command = (editor or "").strip()
    if command:
        # Through `sh` so commands with flags work: "code --wait", "subl -w".
        done = subprocess.run(["sh", "-c", f'{command} "$1"', "sh", str(path)], check=False)
        if done.returncode != 0:
            raise ValueError(f"{command} exited with status {done.returncode}")
        return
    try:
        subprocess.run(["open", "-e", str(path)], check=False)
    except OSError as e:
        raise ValueError(f"opening TextEdit: {e}") from None
    with contextlib.suppress(EOFError):
        input("Opened in TextEdit. Save (⌘S), then press Enter here to continue... ")
