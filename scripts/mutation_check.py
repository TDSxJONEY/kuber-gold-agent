"""Prove the precision test rejects round-up settlement, restoring source afterward."""

import subprocess
import sys
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    target = root / "app" / "core" / "money.py"
    original = target.read_bytes()
    changed = original.replace(b"ROUND_DOWN", b"ROUND_UP")
    if changed == original:
        raise RuntimeError("Rounding expression not found")
    try:
        target.write_bytes(changed)
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "tests/test_money.py::test_exact_round_down_and_residual",
                "-q",
            ],
            cwd=root,
            check=False,
        )
        if result.returncode == 0:
            raise RuntimeError("Precision test did not detect the wrong rounding")
        print("PASS: round-up mutation caused the precision test to fail")
    finally:
        target.write_bytes(original)


if __name__ == "__main__":
    main()
