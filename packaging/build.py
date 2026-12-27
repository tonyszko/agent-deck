"""Run from the checkout after building dashboard/dist."""

import os
import subprocess
import sys
from pathlib import Path

target = Path(os.environ.get("AGENTDECK_DIST", "dist")) / (
    "windows" if os.name == "nt" else "linux"
)
if not Path("dashboard/dist/index.html").is_file():
    sys.exit("Run npm --prefix dashboard run build first")
subprocess.run(
    [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onedir",
        "--name",
        "agentdeck",
        "--log-level",
        "WARN",
        "--distpath",
        str(target),
        "--workpath",
        str(Path("build") / target.name),
        "--specpath",
        ".",
        "--add-data",
        "dashboard/dist:dashboard/dist",
        "--paths",
        "src",
        "--collect-submodules",
        "StreamDeck",
        "--hidden-import",
        "hid",
        "src/agentdeck/__main__.py",
    ],
    check=True,
)

# The Ubuntu runner's libgcc requires glibc 2.35. Use the host runtime
# so the same package can also run on systems with older glibc.
if sys.platform == "linux":
    (target / "agentdeck" / "_internal" / "libgcc_s.so.1").unlink(missing_ok=True)
