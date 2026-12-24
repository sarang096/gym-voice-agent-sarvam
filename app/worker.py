"""python -m app.worker : sends the queue. Safe to run more than one."""
import signal
import threading

from . import logs
from .dispatcher import run_worker

if __name__ == "__main__":
    logs.setup()
    logs.refuse_bad_config()
    stop = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())  # finish the current send, then exit
    run_worker(stop)
