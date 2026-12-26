"""Filter newline-delimited JSON logs by user ID."""

import json
import sys
from pathlib import Path


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python scripts/filter_logs.py LOG_FILE USER_ID")
    for line in Path(sys.argv[1]).open(encoding="utf-8"):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if record.get("user_id") == sys.argv[2]:
            print(line.rstrip())


if __name__ == "__main__":
    main()
