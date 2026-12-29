"""What FouMacro.exe runs."""
import multiprocessing
import sys

from foumacro.__main__ import complain, main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        code = main()
    except Exception:
        complain()
        code = 1
    sys.exit(code)
