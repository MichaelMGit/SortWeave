"""Opt-in real Ollama check using only a newly generated synthetic corpus.

Run from the repository with the editable package installed. No cloud, no moves.
"""

import argparse
import json
import threading
from datetime import datetime, timezone
from pathlib import Path

from sortweave.demo import create_demo
from sortweave.models import SortWeaveError
from sortweave.ollama import Ollama, proposal_for
from sortweave.paths import load_categories
from sortweave.reader import inventory, read_document
from sortweave.runtime import LocalRuntime


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--port", type=int, help="Optional externally managed loopback server")
    args = parser.parse_args()
    target = Path("artifacts") / (
        "live-demo-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    )
    root = create_demo(target)
    expected = json.loads((target / "expected.json").read_text(encoding="utf-8"))["files"]
    runtime = LocalRuntime() if args.port is None else None
    try:
        port = runtime.ensure_running(threading.Event()) if runtime else args.port
        client, categories = Ollama(port), load_categories()
        results = []
        for path in inventory(root):
            try:
                doc = read_document(path)
                suggestion = client.analyze(doc, args.model, categories)
                proposal = proposal_for(doc, suggestion)
                facts = expected[path.name]
                passed = (
                    "error" not in facts
                    and suggestion.category_id == facts["category"]
                    and suggestion.date == facts["date"]
                )
                row = {
                    "file": path.name,
                    "filename": proposal.filename,
                    "category": proposal.category_id,
                    "date": suggestion.date,
                    "approved": proposal.approved,
                    "passed": passed,
                }
            except SortWeaveError as exc:
                row = {
                    "file": path.name,
                    "error": str(exc),
                    "passed": "error" in expected[path.name],
                }
            results.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
        report = {
            "model": args.model,
            "cloud_disabled": client._request("/api/status")["cloud"]["disabled"],
            "results": results,
        }
        (target / "report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"Report: {target / 'report.json'}", flush=True)
        raise SystemExit(0 if all(r["passed"] for r in results) else 1)
    finally:
        if runtime:
            runtime.close()


if __name__ == "__main__":
    main()
