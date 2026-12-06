"""Worker entrypoint: `python -m app.worker`.

Phase 0: starts, logs, and idles until SIGINT/SIGTERM. Phase 2 adds the job loop
(claim -> dispatch -> complete/fail) and the scheduler (impl §6).
"""

import logging
import signal
import threading
from types import FrameType

from app.privacy.logging import configure_logging
from app.settings import settings

log = logging.getLogger("worker")
_stop = threading.Event()


def _request_stop(_signum: int, _frame: FrameType | None) -> None:
    _stop.set()


def main() -> None:
    configure_logging()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    signal.signal(signal.SIGINT, _request_stop)
    signal.signal(signal.SIGTERM, _request_stop)

    log.info("worker started (env=%s)", settings.app_env)
    while not _stop.wait(1.0):
        pass  # Phase 2: claim and run one job per iteration
    log.info("worker stopped")


if __name__ == "__main__":
    main()
