# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Starts Piper from the folder it was packed in (``piper/lib``). Eve runs this file with its own
Python as a separate program; Piper's packages never mix with Eve's."""

import runpy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "lib"))
sys.argv[0] = "piper"
runpy.run_module("piper", run_name="__main__")
