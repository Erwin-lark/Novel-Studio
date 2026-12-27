"""Private stdio lifetime for the bundled server. Run with -I -S -B."""
import os
from pathlib import Path
import signal
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app import main


def monitor_parent():
    # The only writer belongs to the native window process, even after a crash.
    sys.stdin.buffer.read()
    os.kill(os.getpid(), signal.SIGTERM)


threading.Thread(target=monitor_parent, daemon=True).start()
main()
