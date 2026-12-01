"""Create a local macOS .app launcher for this checkout and its venv.

This is a source-checkout launcher, not a standalone Python/Ollama installer.
"""

import plistlib
import shutil
import sys
from pathlib import Path


def main():
    if sys.platform != "darwin":
        raise SystemExit("Run this script on a Mac after setting up the .venv environment.")
    root = Path(__file__).resolve().parents[1]
    app = root / "SortWeave.app"
    executable = app / "Contents/MacOS/SortWeave"
    resources = app / "Contents/Resources"
    executable.parent.mkdir(parents=True, exist_ok=True)
    resources.mkdir(parents=True, exist_ok=True)
    executable.write_text(
        '#!/bin/sh\nROOT="$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)"\nexec "$ROOT/.venv/bin/python" "$ROOT/SortWeave.pyw" "$@"\n',
        encoding="utf-8",
    )
    executable.chmod(0o755)
    shutil.copyfile(root / "src/sortweave/assets/icon.icns", resources / "SortWeave.icns")
    with (app / "Contents/Info.plist").open("wb") as output:
        plistlib.dump(
            {
                "CFBundleName": "SortWeave",
                "CFBundleDisplayName": "SortWeave",
                "CFBundleIdentifier": "io.github.MichaelMGit.SortWeave",
                "CFBundleExecutable": "SortWeave",
                "CFBundlePackageType": "APPL",
                "CFBundleIconFile": "SortWeave.icns",
                "CFBundleShortVersionString": "0.1.0",
                "NSHighResolutionCapable": True,
            },
            output,
        )
    print(app)


if __name__ == "__main__":
    main()
