"""截图策略默认参数。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"


@dataclass
class GridConfig:
    symbol: str = "SPCX.US"

    # 上市 → 今日
    start_date: str = "2026-06-12"
    end_date: str = "2026-07-14"
    period: str = "5m"
    # all = Pre/Intraday/Post/Overnight（券商网格会在延长时段成交）
    session: str = "all"

    # 监控区间（截图）
    lower: float = 16.0
    upper: float = 1600.0

    # 相对基准价触发
    pct: float = 0.005  # 0.5%

    # 仓位
    shares_per_fill: int = 100
    initial_cash: float = 2_000_000.0

    # 美股简化费用：双边万一
    commission_rate: float = 0.0001
    commission_min: float = 0.0

    # 同根 K：open 更靠近 low → 先下后上
    prefer_down_first_when_open_near_low: bool = True

    data_dir: Path = field(default_factory=lambda: DATA_DIR)
    output_dir: Path = field(default_factory=lambda: OUTPUT_DIR)

    def __post_init__(self) -> None:
        if self.lower <= 0 or self.upper <= self.lower:
            raise ValueError("price band must satisfy 0 < lower < upper")
        if not 0 < self.pct < 1:
            raise ValueError("pct must satisfy 0 < pct < 1")
        if self.shares_per_fill <= 0:
            raise ValueError("shares_per_fill must be positive")
        if self.initial_cash <= 0:
            raise ValueError("initial_cash must be positive")

    @property
    def buy_factor(self) -> float:
        return 1.0 - self.pct

    @property
    def sell_factor(self) -> float:
        return 1.0 + self.pct
