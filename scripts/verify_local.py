"""Run local checks and save a report; no hosted CI or model download.

Default checks use synthetic files and simulated LLM responses. Real Ollama
checks are opt-in via --model and --image-model, using installed models only.
"""

import argparse
import json
import os
import platform
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def package_version(name):
    try:
        return version(name)
    except PackageNotFoundError:
        return "not installed"


def test_results(path):
    if not path.is_file():
        return None
    cases = list(ET.parse(path).iter("testcase"))
    failed = [
        case for case in cases if case.find("failure") is not None or case.find("error") is not None
    ]
    skipped = [case for case in cases if case.find("skipped") is not None]
    mac_cases = [case for case in cases if case.get("classname", "").endswith("test_macos")]
    return {
        "collected": len(cases),
        "passed": len(cases) - len(failed) - len(skipped),
        "failed_or_errored": len(failed),
        "skipped": len(skipped),
        "macos_native_passed": sum(
            case.find("skipped") is None and case not in failed for case in mac_cases
        ),
        "skipped_tests": [
            {
                "test": f"{case.get('classname')}.{case.get('name')}",
                "reason": case.find("skipped").get("message", ""),
            }
            for case in skipped
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        help="Also check real automatic startup and synthetic PDF/TXT/MD with this installed model",
    )
    parser.add_argument(
        "--image-model", help="Also check synthetic JPEG/PNG with this installed vision model"
    )
    args = parser.parse_args()
    if os.name != "nt" and sys.platform != "darwin":
        parser.error(
            "Run these desktop checks on Windows or macOS; Linux cannot validate the native adapters."
        )

    target = (
        ROOT
        / "artifacts"
        / ("local-check-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f"))
    )
    target.mkdir(parents=True)
    temporary = target / "tmp"
    temporary.mkdir()
    env = os.environ.copy()
    env.update(
        TEMP=str(temporary), TMP=str(temporary), TMPDIR=str(temporary), PYTHONIOENCODING="utf-8"
    )
    xml_path = target / "tests.xml"
    checks = [
        ("dependencies", ["-m", "pip", "check"]),
        ("lint", ["-m", "ruff", "check", "src", "scripts", "tests", "SortWeave.pyw"]),
        ("format", ["-m", "ruff", "format", "--check", "src", "scripts", "tests", "SortWeave.pyw"]),
        ("tests", ["-m", "pytest", "-q", "-ra", f"--junitxml={xml_path}"]),
    ]
    if args.model:
        checks.append(("ollama_text", ["scripts/verify_startup.py", "--model", args.model]))
    if args.image_model:
        checks.append(("ollama_images", ["scripts/verify_images.py", "--model", args.image_model]))

    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "platform": sys.platform,
        "os_version": platform.release(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "packages": {
            name: package_version(name)
            for name in ("sortweave-local", "pypdf", "Pillow", "defusedxml", "pytest")
        },
        "scope": "automated local checks; synthetic documents only",
        "manual_desktop_review": "not performed by this script",
        "checks": [],
        "overall_passed": False,
    }

    def save():
        (target / "report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    save()
    print("Local SortWeave verification: no GitHub Actions. No model downloads.", flush=True)
    print(f"Report and logs: {target}", flush=True)
    for name, arguments in checks:
        log_path = target / f"{name}.log"
        print(f"Running: {name}...", flush=True)
        started = time.monotonic()
        with log_path.open("w", encoding="utf-8") as log:
            result = subprocess.run(
                [sys.executable, *arguments],
                cwd=ROOT,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        row = {
            "name": name,
            "exit_code": result.returncode,
            "passed": result.returncode == 0,
            "seconds": round(time.monotonic() - started, 2),
            "log": log_path.name,
        }
        report["checks"].append(row)
        if name == "tests":
            report["tests"] = test_results(xml_path)
        save()
        print(f"{name}: {'PASS' if row['passed'] else 'FAIL'} ({row['seconds']} s)", flush=True)
        if not row["passed"]:
            print(f"Details: {log_path}", flush=True)
            break
    report["overall_passed"] = len(report["checks"]) == len(checks) and all(
        row["passed"] for row in report["checks"]
    )
    save()
    if report.get("tests"):
        summary = report["tests"]
        print(
            f"Test: {summary['passed']} passed, {summary['failed_or_errored']} failed, {summary['skipped']} skipped.",
            flush=True,
        )
    if not args.model and not args.image_model:
        print(
            "These checks do not validate your Ollama model. Open SortWeave and select Test image reading to check it.",
            flush=True,
        )
    if os.name == "nt":
        print("macOS-specific tests are skipped on this Windows PC.", flush=True)
    return 0 if report["overall_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
