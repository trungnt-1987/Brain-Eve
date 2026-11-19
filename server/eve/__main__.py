# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Command line entry point: ``python -m eve``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from eve import __version__


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and run the requested command."""
    parser = argparse.ArgumentParser(prog="eve", description="Brain Eve")
    parser.add_argument("--version", action="version", version=f"eve {__version__}")
    parser.parse_args(argv)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
