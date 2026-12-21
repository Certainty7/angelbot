"""Non-blocking Gemini usage, latency and error telemetry for diagnostics."""

import asyncio
import time
from collections import deque
from typing import Dict, Optional

from .cache import BoundedDict


class QuotaGuard:
  """Reduced to passive telemetry; it never refuses or delays a request."""

  def __init__(self):
    self.user_last_call: Dict[int, float] = BoundedDict(5000)
    self.recent_api_timestamps: deque = deque(maxlen=200)
    self.total_api_calls: int = 0
    self.model_usage_stats: Dict[str, int] = {}
    self.model_latency_ms: Dict[str, float] = {}
    self.last_scheduler_error: Optional[str] = None
    self.last_api_error: Optional[str] = None
    self._rpm_lock = asyncio.Lock()

  async def pace_global_rpm(self, high_priority: bool = False) -> float:
    """Record an API attempt without waiting on any rate limiter."""
    stamp = time.monotonic()
    self.recent_api_timestamps.append(stamp)
    self.total_api_calls += 1
    return stamp

  def release_api_timestamp(self, stamp: float) -> None:
    try:
      self.recent_api_timestamps.remove(stamp)
    except ValueError:
      pass

  def record_model_success(self, model: str, elapsed_ms: float) -> None:
    self.model_latency_ms[model] = elapsed_ms
    self.model_usage_stats[model] = self.model_usage_stats.get(model, 0) + 1
