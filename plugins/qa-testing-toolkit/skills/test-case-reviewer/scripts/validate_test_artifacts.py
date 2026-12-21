#!/usr/bin/env python3
"""Read-only V4 case/module checks and legacy validation via the shared contract."""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "test-case-generator" / "scripts"))
from test_case_contract import main

if __name__ == "__main__":
    raise SystemExit(main())
