# PURPOSE: Reusable leak + injection scan for any text (SCP, OpenGrimoire, CI), outside the Moltbook DB pipeline.
# DEPENDENCIES: stdlib only; src.analyzers.leak, src.analyzers.injection
# MODIFICATION NOTES: Output carries redacted snippets only (same contract as the analyzers); never raw input text.
"""watchtower_scan: wrap the leak and injection analyzers as a library call and a CLI.

Library:
    from src.watchtower_scan import scan_text
    findings = scan_text("Bearer sk-...", source="note.md")  # list of dicts, redacted

CLI (reads files, or stdin when no paths / path is "-"):
    python -m src.watchtower_scan [--analyzers leak,injection] [--fail-on high|medium|low|none] [PATH ...]

Prints one JSON document: {"version": 1, "findings": [...], "counts": {...}}.
Exit code: 0 = nothing at/above --fail-on, 1 = findings at/above it, 2 = usage or read error.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Dict, Iterable, List, Optional, Sequence

from .analyzers import injection, leak

SCHEMA_VERSION = 1
ANALYZERS = {"leak": leak.scan_text, "injection": injection.scan_text}
SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3}


def scan_text(
    text: Optional[str],
    source: Optional[str] = None,
    analyzers: Iterable[str] = ("leak", "injection"),
) -> List[Dict[str, Optional[str]]]:
    """Scan one text blob; return redacted findings as plain dicts (JSON-ready)."""
    out: List[Dict[str, Optional[str]]] = []
    for name in analyzers:
        if name not in ANALYZERS:
            raise ValueError(f"unknown analyzer: {name}")
        for f in ANALYZERS[name](text, post_id=None, comment_id=None):
            out.append(
                {
                    "analyzer": name,
                    "rule_id": f.rule_id,
                    "severity": f.severity,
                    "redacted_snippet": f.redacted_snippet,
                    "source": source,
                }
            )
    return out


def summarize(findings: Sequence[Dict[str, Optional[str]]]) -> Dict[str, int]:
    counts = {"total": len(findings), "high": 0, "medium": 0, "low": 0}
    for f in findings:
        sev = f.get("severity") or ""
        if sev in counts:
            counts[sev] += 1
    return counts


def should_fail(findings: Sequence[Dict[str, Optional[str]]], fail_on: str) -> bool:
    if fail_on == "none":
        return False
    floor = SEVERITY_RANK[fail_on]
    return any(SEVERITY_RANK.get(f.get("severity") or "", 0) >= floor for f in findings)


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="watchtower_scan", description="Redacted leak/injection scan of text files or stdin.")
    p.add_argument("paths", nargs="*", help="files to scan; '-' or none reads stdin")
    p.add_argument("--analyzers", default="leak,injection", help="comma list of: " + ",".join(ANALYZERS))
    p.add_argument("--fail-on", default="high", choices=["high", "medium", "low", "none"])
    args = p.parse_args(argv)

    names = [n.strip() for n in args.analyzers.split(",") if n.strip()]
    bad = [n for n in names if n not in ANALYZERS]
    if bad or not names:
        print(f"watchtower_scan: unknown analyzer(s): {','.join(bad) or '(none)'}", file=sys.stderr)
        return 2

    findings: List[Dict[str, Optional[str]]] = []
    for path in args.paths or ["-"]:
        try:
            if path == "-":
                text, source = sys.stdin.read(), "<stdin>"
            else:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    text, source = fh.read(), path
        except OSError as e:
            print(f"watchtower_scan: cannot read {path}: {e.strerror}", file=sys.stderr)
            return 2
        findings.extend(scan_text(text, source=source, analyzers=names))

    json.dump({"version": SCHEMA_VERSION, "findings": findings, "counts": summarize(findings)}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 1 if should_fail(findings, args.fail_on) else 0


if __name__ == "__main__":
    sys.exit(main())
