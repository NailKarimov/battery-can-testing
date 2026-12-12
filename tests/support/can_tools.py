"""Small helpers the tests share. Kept out of conftest so any test file can import them plainly."""

from __future__ import annotations

import os
import shutil
import subprocess


def vcan_is_up(channel: str = "") -> bool:
    """Whether SocketCAN has the interface a run wants. Missing is a skip, never a failure."""
    channel = channel or os.getenv("VCAN", "vcan0")
    if not shutil.which("ip"):
        return False
    found = subprocess.run(["ip", "-o", "link", "show", channel], capture_output=True, check=False)
    return found.returncode == 0
