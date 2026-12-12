"""Entry point for the packaged build: python -m klim, without needing the module syntax."""
import sys

from klim.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
