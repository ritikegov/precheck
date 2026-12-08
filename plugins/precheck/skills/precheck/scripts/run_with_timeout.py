#!/usr/bin/env python3
"""Run a command with a time limit, on Linux, macOS and Windows (Git Bash / WSL).

Usage: run_with_timeout.py <seconds> <command> [args...]
Exit code: the command's own, or 124 if it ran out of time (like GNU timeout), 127 if not found.
Use it instead of `timeout`, which macOS does not have.
"""
import subprocess
import sys


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    limit = float(sys.argv[1])
    try:
        return subprocess.run(sys.argv[2:], timeout=limit).returncode
    except subprocess.TimeoutExpired:
        print(f"run_with_timeout: stopped after {limit:.0f}s: {' '.join(sys.argv[2:])}", file=sys.stderr)
        return 124
    except FileNotFoundError:
        print(f"run_with_timeout: command not found: {sys.argv[2]}", file=sys.stderr)
        return 127


if __name__ == "__main__":
    sys.exit(main())
