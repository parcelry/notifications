import logging
import threading

log = logging.getLogger("mailer.retry")


class RetryJob:
    """Re-attempts deliveries that are due: failed ones after their backoff
    and pending ones that were never sent (core-api down, worker restart,
    manual retry through the API)."""

    def __init__(self, store, deliverer, poll_seconds=5, batch_size=50):
        self.store = store
        self.deliverer = deliverer
        self.poll_seconds = poll_seconds
        self.batch_size = batch_size
        self._stop = threading.Event()
        self._thread = None

    def run_once(self):
        """Returns {delivery id: status} for everything attempted."""
        results = {}
        for delivery_id in self.store.due(self.batch_size):
            if self._stop.is_set():
                break
            status = self.deliverer.attempt(delivery_id)
            if status is not None:
                results[delivery_id] = status
        return results

    def run_forever(self):
        log.info("retry job started, polling every %ss", self.poll_seconds)
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception:
                log.exception("retry run failed")
                self.store.db.close()
            self._stop.wait(self.poll_seconds)
        log.info("retry job stopped")

    def start(self):
        self._thread = threading.Thread(target=self.run_forever, name="retry-job", daemon=True)
        self._thread.start()
        return self._thread

    def stop(self, timeout=10):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)
