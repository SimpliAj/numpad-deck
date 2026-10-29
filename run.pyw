import os
import sys

# Development launcher: `pythonw run.pyw` works from any working directory (used by autostart).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from numpad_deck.__main__ import main

main()
