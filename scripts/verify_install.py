"""Offline fresh-venv check of a built wheel, without reading personal documents."""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument(
        "--links", type=Path, required=True, help="Directory with local dependency wheels"
    )
    args = parser.parse_args()
    wheel, links = args.wheel.resolve(), args.links.resolve()
    if not wheel.is_file() or not links.is_dir():
        parser.error(
            "Built wheel/dependency directory missing; build the package and collect its dependency wheels first."
        )
    target = (
        ROOT
        / "artifacts"
        / ("install-check-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f"))
    )
    target.mkdir()
    environment = target / "fresh venv"
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    steps = [
        ("venv", [sys.executable, "-m", "venv", str(environment)]),
        (
            "offline_install",
            [
                str(python),
                "-m",
                "pip",
                "install",
                "--no-index",
                "--find-links",
                str(links),
                str(wheel),
            ],
        ),
        ("dependencies", [str(python), "-m", "pip", "check"]),
        (
            "installed_smoke",
            [
                str(python),
                "-I",
                str(ROOT / "scripts/install_smoke.py"),
                "--output",
                str(target / "synthetic check with spaces"),
            ],
        ),
    ]
    report = {"wheel": wheel.name, "passed": False, "checks": []}
    env = os.environ.copy()
    temporary = target / "tmp"
    temporary.mkdir()
    env.update(
        TEMP=str(temporary), TMP=str(temporary), TMPDIR=str(temporary), PYTHONIOENCODING="utf-8"
    )
    print(f"Fresh offline installation report: {target}", flush=True)
    for name, command in steps:
        with (target / f"{name}.log").open("w", encoding="utf-8") as log:
            result = subprocess.run(
                command, cwd=target, env=env, stdout=log, stderr=subprocess.STDOUT
            )
        report["checks"].append({"name": name, "exit_code": result.returncode})
        (target / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"{name}: {'PASS' if result.returncode == 0 else 'FAIL'}", flush=True)
        if result.returncode:
            return 1
    report["passed"] = True
    (target / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
