"""Command entry point for the standalone preference scheduler."""
import signal
import threading

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.worker.scheduler import JobDiscoverySchedulerWorker


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    worker = JobDiscoverySchedulerWorker(settings=settings)
    worker.start()

    stop_requested = threading.Event()
    signal.signal(signal.SIGINT, lambda _signum, _frame: stop_requested.set())
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, lambda _signum, _frame: stop_requested.set())
    try:
        stop_requested.wait()
    finally:
        worker.shutdown()


if __name__ == "__main__":
    main()
