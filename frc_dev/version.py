"""The library's version and, when run from a git checkout, its commit. Information only: nothing gates on it."""
import subprocess
from pathlib import Path

from frc_dev import __version__


def commit():
    """The checkout's commit, or None when the package is installed without git metadata."""
    here = Path(__file__).resolve().parent.parent
    try:
        done = subprocess.run(["git", "-C", str(here), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    sha = done.stdout.strip()
    return sha if done.returncode == 0 and len(sha) == 40 else None


def generator():
    """The block every output carries, so a reader knows which library made it."""
    return {"name": "frc-dev-kernel", "version": __version__, "commit": commit()}
