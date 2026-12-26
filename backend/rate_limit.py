"""Credit-protection rate limiter for live (paid) Sarvam API requests.

Cached demo responses never touch this limiter. Only requests that would call
the live Sarvam API consume quota: per-IP hourly, per-IP daily, and a hard
global daily cap. Counters are in-memory, keyed by IST calendar days.
"""

from __future__ import annotations

import ipaddress
import os
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))


def _env_int(name: str, default: int) -> int:
    try:
        return max(0, int(os.getenv(name, str(default)).strip()))
    except ValueError:
        return default


def _valid_ip(value: str) -> str | None:
    value = value.strip().strip('"')
    if value.startswith("[") and "]" in value:
        value = value[1 : value.index("]")]
    elif value.count(":") == 1 and "." in value:
        value = value.split(":", 1)[0]
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def client_ip(headers: Any, fallback: str | None) -> str:
    """Resolve the client IP using the right-most X-Forwarded-For entry appended by the trusted proxy.

    Never trust spoofable third-party headers (cf-connecting-ip, fly-client-ip, true-client-ip)
    or the client-controlled left-most X-Forwarded-For entry.
    """
    xff = headers.get("x-forwarded-for")
    if xff:
        # Right-most valid entry is appended by AWS Lightsail's load balancer and cannot be spoofed by clients.
        for part in reversed(xff.split(",")):
            ip = _valid_ip(part)
            if ip:
                return ip
    if fallback:
        ip = _valid_ip(fallback)
        if ip:
            return ip
        return fallback
    return "unknown"


class LiveCallLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ip_hour: dict[str, deque[float]] = defaultdict(deque)
        self._ip_day: dict[tuple[str, str], int] = defaultdict(int)
        self._global_day: dict[str, int] = defaultdict(int)

    @property
    def ip_hourly_limit(self) -> int:
        return _env_int("LIVE_IP_HOURLY_LIMIT", 20)

    @property
    def ip_daily_limit(self) -> int:
        return _env_int("LIVE_IP_DAILY_LIMIT", 30)

    @property
    def global_daily_limit(self) -> int:
        return _env_int("LIVE_GLOBAL_DAILY_LIMIT", 250)

    def reset(self) -> None:
        with self._lock:
            self._ip_hour.clear()
            self._ip_day.clear()
            self._global_day.clear()

    def check_and_consume(self, ip: str, cost: int = 1, now: float | None = None) -> tuple[bool, str, int]:
        """Atomically reserve ``cost`` live calls. Returns (allowed, reason, retry_after_s)."""
        now = time.time() if now is None else now
        now_ist = datetime.fromtimestamp(now, IST)
        day = now_ist.strftime("%Y-%m-%d")
        midnight = now_ist.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        to_midnight = max(1, int(midnight.timestamp() - now))
        with self._lock:
            if self._global_day[day] + cost > self.global_daily_limit:
                return False, "global_daily", to_midnight
            if self._ip_day[(ip, day)] + cost > self.ip_daily_limit:
                return False, "ip_daily", to_midnight
            window = self._ip_hour[ip]
            while window and now - window[0] >= 3600:
                window.popleft()
            if len(window) + cost > self.ip_hourly_limit:
                retry = max(1, int(3600 - (now - window[0]))) if window else 3600
                return False, "ip_hourly", retry
            for _ in range(cost):
                window.append(now)
            self._ip_day[(ip, day)] += cost
            self._global_day[day] += cost
            if len(self._global_day) > 3:
                for d in [d for d in self._global_day if d != day]:
                    self._global_day.pop(d, None)
                for k in [k for k in self._ip_day if k[1] != day]:
                    self._ip_day.pop(k, None)
            return True, "ok", 0

    def snapshot(self) -> dict[str, Any]:
        day = datetime.now(IST).strftime("%Y-%m-%d")
        with self._lock:
            used = self._global_day.get(day, 0)
        return {
            "global_daily_limit": self.global_daily_limit,
            "global_daily_used": used,
            "ip_hourly_limit": self.ip_hourly_limit,
            "ip_daily_limit": self.ip_daily_limit,
        }


live_limiter = LiveCallLimiter()


class VoiceAgentLimiter(LiveCallLimiter):
    """Separate quota for Sarvam Voice Agents (Samvaad) session requests.

    Each proxied signed-URL request can start a live voice call that spends
    Voice Agent credits, so it gets its own strict per-IP hourly and global
    daily caps, independent of the text/voice Q&A limiter.
    """

    @property
    def ip_hourly_limit(self) -> int:
        return _env_int("VOICE_AGENT_IP_HOURLY_LIMIT", 5)

    @property
    def ip_daily_limit(self) -> int:
        # No separate per-IP daily cap requested; the hourly window governs per IP.
        return 10**9

    @property
    def global_daily_limit(self) -> int:
        return _env_int("VOICE_AGENT_GLOBAL_DAILY_LIMIT", 25)

    def snapshot(self) -> dict[str, Any]:
        day = datetime.now(IST).strftime("%Y-%m-%d")
        with self._lock:
            used = self._global_day.get(day, 0)
        return {
            "global_daily_limit": self.global_daily_limit,
            "global_daily_used": used,
            "ip_hourly_limit": self.ip_hourly_limit,
        }


voice_agent_limiter = VoiceAgentLimiter()
