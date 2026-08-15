"""
seed_data.py — validates that the simulated data directory is complete
and well-formed. Run this before starting the server for the first time.

Usage:
    python scripts/seed_data.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"

REQUIRED_PATHS = [
    DATA / "logs" / "course-catalog" / "2026-08-14.jsonl",
    DATA / "logs" / "authentication" / "2026-08-14.jsonl",
    DATA / "logs" / "enrollment" / "2026-08-14.jsonl",
    DATA / "deployments" / "deployments_index.json",
    DATA / "deployments" / "DEP-5482.json",
    DATA / "deployments" / "DEP-5483.json",
    DATA / "deployments" / "DEP-5484.json",
    DATA / "incidents" / "INC-2024-001.json",
    DATA / "incidents" / "INC-2024-002.json",
    DATA / "incidents" / "INC-2024-003.json",
    DATA / "incidents" / "INC-2024-004.json",
    DATA / "incidents" / "INC-2024-005.json",
    DATA / "runbooks" / "db-connection-pool-exhaustion.md",
    DATA / "runbooks" / "bad-deployment-rollback.md",
    DATA / "runbooks" / "redis-failure.md",
    DATA / "runbooks" / "downstream-latency.md",
    DATA / "runbooks" / "authentication-failure.md",
    DATA / "services" / "course-catalog.json",
    DATA / "services" / "authentication.json",
    DATA / "services" / "enrollment.json",
    DATA / "services" / "notification.json",
    DATA / "services" / "student-profile.json",
    DATA / "metrics" / "course-catalog" / "2026-08-14.json",
    DATA / "metrics" / "course-catalog" / "health.json",
    DATA / "metrics" / "authentication" / "health.json",
    DATA / "metrics" / "enrollment" / "health.json",
]


def validate_json_file(path: Path) -> bool:
    try:
        json.loads(path.read_text())
        return True
    except json.JSONDecodeError as e:
        print(f"  INVALID JSON: {path.relative_to(ROOT)} — {e}")
        return False


def validate_jsonl_file(path: Path) -> bool:
    ok = True
    with path.open() as fh:
        for i, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                json.loads(line)
            except json.JSONDecodeError as e:
                print(f"  INVALID JSONL line {i}: {path.relative_to(ROOT)} — {e}")
                ok = False
    return ok


def main() -> int:
    print("Validating simulated data files...\n")
    errors = 0

    for path in REQUIRED_PATHS:
        rel = path.relative_to(ROOT)
        if not path.exists():
            print(f"  MISSING: {rel}")
            errors += 1
            continue

        if path.suffix == ".json":
            ok = validate_json_file(path)
        elif path.suffix == ".jsonl":
            ok = validate_jsonl_file(path)
        else:
            ok = True  # .md files are just text

        status = "OK" if ok else "INVALID"
        print(f"  [{status}] {rel}")
        if not ok:
            errors += 1

    print(f"\n{'All files valid.' if errors == 0 else f'{errors} error(s) found.'}")
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
