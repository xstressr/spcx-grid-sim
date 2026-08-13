"""Longbridge 分钟 K 线拉取与缓存（默认含盘前/盘后/夜盘）。"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from spcx_grid_sim.config import GridConfig


@dataclass
class Bar:
    time: str
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    session: str = ""


def _cache_path(cfg: GridConfig) -> Path:
    sess = getattr(cfg, "session", "all")
    name = (
        f"{cfg.symbol.replace('.', '_')}_{cfg.period}_{sess}_"
        f"{cfg.start_date}_{cfg.end_date}.json"
    )
    return cfg.data_dir / name


def load_cached_bars(cfg: GridConfig) -> list[Bar] | None:
    path = _cache_path(cfg)
    if not path.exists():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    bars = []
    for row in raw["bars"]:
        bars.append(
            Bar(
                time=row["time"],
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                volume=float(row.get("volume") or 0),
                session=str(row.get("session") or ""),
            )
        )
    return bars


def save_cached_bars(cfg: GridConfig, bars: list[Bar], source: str) -> Path:
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    path = _cache_path(cfg)
    payload = {
        "symbol": cfg.symbol,
        "period": cfg.period,
        "session": getattr(cfg, "session", "all"),
        "start_date": cfg.start_date,
        "end_date": cfg.end_date,
        "source": source,
        "fetched_at": datetime.utcnow().isoformat() + "Z",
        "bars": [asdict(b) for b in bars],
        "qa": qa_coverage(bars),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def qa_coverage(bars: list[Bar]) -> dict[str, Any]:
    """行情完整性摘要，便于发现截断/缺延长时段。"""
    if not bars:
        return {"n": 0}
    by_day = Counter(b.time[:10] for b in bars)
    sessions = Counter((b.session or "Unknown") for b in bars)
    tradable = [b for b in bars if b.volume > 0]
    return {
        "n": len(bars),
        "first": bars[0].time,
        "last": bars[-1].time,
        "zero_volume_bars": sum(b.volume <= 0 for b in bars),
        "first_tradable": tradable[0].time if tradable else None,
        "sessions": dict(sessions),
        "bars_per_utc_day": dict(sorted(by_day.items())),
        "min_low": min(b.low for b in bars),
        "max_high": max(b.high for b in bars),
    }


def _extract_rows(data: Any) -> list[dict]:
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data
    if isinstance(data, dict):
        for key in ("candlesticks", "data", "bars", "klines", "list"):
            v = data.get(key)
            if isinstance(v, list) and v and isinstance(v[0], dict):
                return v
        for v in data.values():
            found = _extract_rows(v)
            if found:
                return found
    return []


def _parse_bars(rows: list[dict]) -> list[Bar]:
    bars: list[Bar] = []
    for r in rows:
        t = str(r.get("time") or r.get("timestamp") or "")
        bars.append(
            Bar(
                time=t,
                open=float(r["open"]),
                high=float(r["high"]),
                low=float(r["low"]),
                close=float(r["close"]),
                volume=float(r.get("volume") or 0),
                session=str(r.get("session") or r.get("trade_session") or ""),
            )
        )
    bars.sort(key=lambda b: b.time)
    return bars


def _fetch_range(cfg: GridConfig, start: str, end: str) -> list[Bar]:
    if shutil.which("longbridge") is None:
        raise RuntimeError("longbridge CLI not found in PATH")

    session = getattr(cfg, "session", "all")
    cmd = [
        "longbridge",
        "kline",
        "history",
        cfg.symbol,
        "--period",
        cfg.period,
        "--start",
        start,
        "--end",
        end,
        "--format",
        "json",
    ]
    # 默认 all：含 Pre / Intraday / Post / Overnight（截图网格会在延长时段成交）
    if session and session != "intraday":
        cmd.extend(["--session", session])

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"longbridge failed ({start}..{end}): {proc.stderr.strip() or proc.stdout.strip()}"
        )
    data = json.loads(proc.stdout)
    return _parse_bars(_extract_rows(data))


def fetch_longbridge(cfg: GridConfig) -> list[Bar]:
    """按自然日逐日拉取，避免分钟线+延长时段被 API 截断。"""
    start = datetime.strptime(cfg.start_date, "%Y-%m-%d").date()
    end = datetime.strptime(cfg.end_date, "%Y-%m-%d").date()
    all_bars: list[Bar] = []
    seen: set[str] = set()
    cur = start
    while cur <= end:
        day_bars = _fetch_range(cfg, cur.isoformat(), cur.isoformat())
        for b in day_bars:
            if b.time not in seen:
                seen.add(b.time)
                all_bars.append(b)
        cur += timedelta(days=1)

    if not all_bars:
        raise RuntimeError("longbridge returned 0 bars")
    all_bars.sort(key=lambda b: b.time)

    qa = qa_coverage(all_bars)
    # 硬校验：延长时段必须出现（否则结果会系统性低估触发次数）
    sessions = set(qa.get("sessions", {}).keys())
    if getattr(cfg, "session", "all") == "all":
        if not ({"Pre", "Post", "Overnight"} & sessions):
            raise RuntimeError(
                f"expected extended-hours sessions, got {sessions}. "
                "Check --session all support."
            )
        if not any(b.volume > 0 for b in all_bars):
            raise RuntimeError("no positive-volume bars; data is not tradable")
    return all_bars


def load_bars(cfg: GridConfig, refresh: bool = False) -> tuple[list[Bar], str, dict]:
    if not refresh:
        cached = load_cached_bars(cfg)
        if cached:
            meta = json.loads(_cache_path(cfg).read_text(encoding="utf-8"))
            # 拒绝旧的「仅常规盘」缓存
            # 每次用当前代码重算 QA，避免旧缓存缺少新增校验字段。
            qa = qa_coverage(cached)
            sessions = set((qa.get("sessions") or {}).keys())
            if getattr(cfg, "session", "all") == "all" and not (
                {"Pre", "Post", "Overnight"} & sessions
            ):
                refresh = True
            else:
                return cached, str(meta.get("source", "cache")), qa

    bars = fetch_longbridge(cfg)
    save_cached_bars(cfg, bars, "longbridge_session_all")
    return bars, "longbridge_session_all", qa_coverage(bars)
