"""0.5% 基准价滚动网格引擎。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from spcx_grid_sim.config import GridConfig
from spcx_grid_sim.data_longbridge import Bar

Side = Literal["buy", "sell"]


@dataclass
class Lot:
    shares: int
    buy_price: float
    buy_fee_per_share: float = 0.0


@dataclass
class Fill:
    time: str
    side: Side
    price: float
    shares: int
    fee: float
    base_before: float
    base_after: float
    note: str = ""


@dataclass
class EngineState:
    cash: float
    base: float | None = None
    lots: list[Lot] = field(default_factory=list)
    fills: list[Fill] = field(default_factory=list)
    realized_pnl: float = 0.0
    total_fees: float = 0.0
    trigger_count: int = 0
    buy_shares: int = 0
    sell_shares: int = 0
    halted: bool = False
    halt_reason: str = ""
    equity_curve: list[tuple[str, float]] = field(default_factory=list)
    peak_equity: float = 0.0
    max_drawdown: float = 0.0


class PctGridEngine:
    def __init__(self, cfg: GridConfig):
        self.cfg = cfg
        self.state = EngineState(cash=cfg.initial_cash)

    def commission(self, notional: float) -> float:
        fee = notional * self.cfg.commission_rate
        return max(self.cfg.commission_min, fee)

    def position_shares(self) -> int:
        return sum(lot.shares for lot in self.state.lots)

    def position_cost(self) -> float:
        return sum(
            lot.shares * (lot.buy_price + lot.buy_fee_per_share)
            for lot in self.state.lots
        )

    def in_band(self, price: float) -> bool:
        return self.cfg.lower - 1e-9 <= price <= self.cfg.upper + 1e-9

    def mark_equity(self, bar: Bar) -> float:
        equity = self.state.cash + self.position_shares() * bar.close
        self.state.equity_curve.append((bar.time, equity))
        if equity > self.state.peak_equity:
            self.state.peak_equity = equity
        if self.state.peak_equity > 0:
            dd = (self.state.peak_equity - equity) / self.state.peak_equity
            if dd > self.state.max_drawdown:
                self.state.max_drawdown = dd
        return equity

    def _buy(self, bar: Bar, price: float) -> bool:
        if not self.in_band(price):
            return False
        shares = self.cfg.shares_per_fill
        notional = price * shares
        fee = self.commission(notional)
        total = notional + fee
        if total > self.state.cash + 1e-9:
            return False
        base_before = self.state.base if self.state.base is not None else price
        self.state.cash -= total
        self.state.total_fees += fee
        self.state.lots.append(
            Lot(shares=shares, buy_price=price, buy_fee_per_share=fee / shares)
        )
        self.state.base = price
        self.state.trigger_count += 1
        self.state.buy_shares += shares
        self.state.fills.append(
            Fill(
                time=bar.time,
                side="buy",
                price=price,
                shares=shares,
                fee=fee,
                base_before=base_before,
                base_after=price,
                note="pct_buy",
            )
        )
        return True

    def _sell(self, bar: Bar, price: float) -> bool:
        if not self.in_band(price):
            return False
        shares_need = self.cfg.shares_per_fill
        available = self.position_shares()
        if available <= 0:
            # 无仓可卖：仍更新基准（部分券商网格如此）；此处不更新、不算触发
            return False
        shares = min(shares_need, available)
        # FIFO 出仓
        remaining = shares
        realized = 0.0
        new_lots: list[Lot] = []
        for lot in self.state.lots:
            if remaining <= 0:
                new_lots.append(lot)
                continue
            take = min(lot.shares, remaining)
            realized += (price - lot.buy_price - lot.buy_fee_per_share) * take
            lot.shares -= take
            remaining -= take
            if lot.shares > 0:
                new_lots.append(lot)
        self.state.lots = new_lots

        notional = price * shares
        fee = self.commission(notional)
        base_before = self.state.base if self.state.base is not None else price
        self.state.cash += notional - fee
        self.state.total_fees += fee
        self.state.realized_pnl += realized - fee
        self.state.base = price
        self.state.trigger_count += 1
        self.state.sell_shares += shares
        self.state.fills.append(
            Fill(
                time=bar.time,
                side="sell",
                price=price,
                shares=shares,
                fee=fee,
                base_before=base_before,
                base_after=price,
                note="pct_sell",
            )
        )
        return True

    def _fire_down(self, bar: Bar, start: float, end: float) -> None:
        """沿一个实际下行路径段触发；成交价必须位于 ``[end, start]``。"""
        if self.state.base is None:
            return
        guard = 0
        while guard < 500:
            guard += 1
            target = self.state.base * self.cfg.buy_factor
            # target 高于段起点表示开段时价格已经越过该档。本模型不伪造
            # target 成交；真实跳空需要单独的 gap/fill policy。
            if target > start + 1e-9 or target < end - 1e-9:
                break
            if not self.in_band(target):
                self.state.halted = True
                self.state.halt_reason = f"buy target {target:.4f} outside band"
                break
            if not self._buy(bar, target):
                break

    def _fire_up(self, bar: Bar, start: float, end: float) -> None:
        """沿一个实际上行路径段触发；成交价必须位于 ``[start, end]``。"""
        if self.state.base is None:
            return
        guard = 0
        while guard < 500:
            guard += 1
            target = self.state.base * self.cfg.sell_factor
            if target < start - 1e-9 or target > end + 1e-9:
                break
            if not self.in_band(target):
                self.state.halted = True
                self.state.halt_reason = f"sell target {target:.4f} outside band"
                break
            if not self._sell(bar, target):
                # 无库存：把 base 上移到 target，避免死锁在无法卖的状态
                # 更贴近「只在有仓时卖」：不更新 base，跳出
                break

    def process_bar(self, bar: Bar) -> None:
        # 没有成交量的供应商占位 K 线不可用于初始化基准或制造成交。
        if bar.volume <= 0:
            self.mark_equity(bar)
            return

        if self.state.base is None:
            # 上市首根：以 open 为基准，不立刻成交
            if self.in_band(bar.open):
                self.state.base = bar.open
            else:
                self.state.halted = True
                self.state.halt_reason = f"open {bar.open} outside band"
                self.mark_equity(bar)
                return

        # 收盘价破带：停止新开（本引擎买卖都算新开触发）
        if not self.in_band(bar.close):
            self.state.halted = True
            self.state.halt_reason = f"close {bar.close:.4f} outside [{self.cfg.lower}, {self.cfg.upper}]"

        if self.state.halted and not self.in_band(bar.low) and not self.in_band(bar.high):
            self.mark_equity(bar)
            return

        # OHLC 无法恢复真实路径。这里明确采用“先走离 open 较近的极值”
        # 这一教学代理，再回到另一极值，最后走向 close。
        down_first = (bar.open - bar.low) <= (bar.high - bar.open)
        if not self.cfg.prefer_down_first_when_open_near_low:
            down_first = not down_first

        if down_first:
            path = (bar.open, bar.low, bar.high, bar.close)
        else:
            path = (bar.open, bar.high, bar.low, bar.close)

        for start, end in zip(path, path[1:]):
            if end < start:
                self._fire_down(bar, start, end)
            elif end > start:
                self._fire_up(bar, start, end)

        self.mark_equity(bar)
