#!/usr/bin/env python3
"""Run the shared handbook link proofreading smoke."""

import sys


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    from smoke_local_link_check import main

    raise SystemExit(main())
