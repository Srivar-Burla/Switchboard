"""Entry point. `python sb.py serve` runs the connector for Claude; `python sb.py accounts` opens the account page."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from switchboard.__main__ import main  # noqa: E402

if __name__ == "__main__":
    main()
