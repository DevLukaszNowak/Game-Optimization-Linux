"""HelixSR panel: background status queries and one running operation."""
from concurrent.futures import ThreadPoolExecutor
import time


class HelixSrController:
    def __init__(self, app, service):
        self.app, self.service = app, service
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="helixsr")
        self.queries, self.cache, self.checked = {}, {}, {}

    def status(self, key, force=False):
        future = self.queries.get(key)
        if future is not None and future.done():
            self.queries.pop(key)
            try:
                self.cache[key] = future.result()
            except Exception as error:  # shown in the panel
                self.cache[key] = {"success": False, "error": str(error)}
            self.checked[key] = time.monotonic()
        stale = force or time.monotonic() - self.checked.get(key, 0) > 10
        if key not in self.queries and stale:
            game = self.app._resolve_game(key, show_error=False)
            if game:
                self.queries[key] = self.executor.submit(self.service.status, game)
        return {**self.cache.get(key, {}), "job": self.service.job_status(), "checking": key in self.queries}

    def start(self, key, action, values):
        game = self.app._resolve_game(key, show_error=False)
        if game is None:
            return False
        started = self.service.start(action, game, dict(values or {}))
        self.checked.clear()
        return started

    def shutdown(self):
        self.executor.shutdown(wait=False, cancel_futures=True)
