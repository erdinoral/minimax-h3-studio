"""GPU gate between the local director LLM and video production.

Video work and a GPU LLM request must not overlap. CPU requests may run
while video is busy. Locks are released on error, timeout, and cancel.
"""
from __future__ import annotations

import threading
import time
from typing import Optional


class GpuBusy(RuntimeError):
    def __init__(self, message: str, *, waitable: bool = True):
        super().__init__(message)
        self.waitable = waitable


class GpuGate:
    def __init__(self) -> None:
        self._cv = threading.Condition()
        self.llm_holders = 0
        self.video_active = False
        self._cancel = False

    def set_video_active(self, active: bool) -> None:
        with self._cv:
            self.video_active = bool(active)
            if not self.video_active:
                self._cv.notify_all()

    def request_cancel(self) -> None:
        with self._cv:
            self._cancel = True
            self._cv.notify_all()

    def clear_cancel(self) -> None:
        with self._cv:
            self._cancel = False

    def acquire_llm(self, device: str, *, wait: bool = False, timeout: float = 120.0) -> str:
        chosen = "cpu" if str(device or "").lower() == "cpu" else "gpu"
        if chosen == "cpu":
            return "cpu"
        deadline = time.time() + max(0.1, float(timeout))
        with self._cv:
            self._cancel = False
            if self.video_active and not wait:
                raise GpuBusy("A video job is using the GPU. Wait, cancel, or switch the director to CPU.")
            while self.video_active:
                if self._cancel:
                    raise GpuBusy("Local GPU request cancelled.", waitable=False)
                remaining = deadline - time.time()
                if remaining <= 0:
                    raise GpuBusy("Timed out waiting for the video job to release the GPU.")
                self._cv.wait(min(0.25, remaining))
            self.llm_holders += 1
            return "gpu"

    def release_llm(self, device: str) -> None:
        if str(device or "") != "gpu":
            return
        with self._cv:
            self.llm_holders = max(0, self.llm_holders - 1)
            self._cv.notify_all()

    def wait_llm_idle(self, timeout: float = 180.0) -> None:
        deadline = time.time() + max(0.1, float(timeout))
        with self._cv:
            while self.llm_holders > 0:
                remaining = deadline - time.time()
                if remaining <= 0:
                    raise GpuBusy("Timed out waiting for the local LLM to release memory.")
                self._cv.wait(min(0.25, remaining))

    def snapshot(self) -> dict:
        with self._cv:
            return {
                "llm_holders": self.llm_holders,
                "video_active": self.video_active,
                "cancelled": self._cancel,
            }


gpu_gate = GpuGate()


def video_busy_hook() -> bool:
    return bool(gpu_gate.video_active)
