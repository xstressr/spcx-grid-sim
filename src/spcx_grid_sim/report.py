"""报告输出。"""

from __future__ import annotations

import csv
import json
from dataclasses import asdict
from pathlib import Path

from spcx_grid_sim.config import GridConfig
from spcx_grid_sim.data_longbridge import Bar
from spcx_grid_sim.grid_engine import EngineState, Fill


def summarize(cfg: GridConfig, state: EngineState, bars: list[Bar], source: str) -> dict:
    last = bars[-1]
    shares = sum(lot.shares for lot in state.lots)
    market_value = shares * last.close
    equity = state.cash + market_value
    cost = sum(
        lot.shares * (lot.buy_price + lot.buy_fee_per_share)
        for lot in state.lots
    )
    unrealized = market_value - cost
    total_pnl = equity - cfg.initial_cash
    avg_cost = (cost / shares) if shares else 0.0

    return {
        "symbol": cfg.symbol,
        "window": f"{cfg.start_date} ~ {cfg.end_date}",
        "period": cfg.period,
        "data_source": source,
        "bars": len(bars),
        "strategy": {
            "type": "percentage_base_grid",
            "lower": cfg.lower,
            "upper": cfg.upper,
            "pct": cfg.pct,
            "pct_display": f"{cfg.pct * 100:.2f}%",
            "shares_per_fill": cfg.shares_per_fill,
            "initial_cash": cfg.initial_cash,
            "commission_rate": cfg.commission_rate,
            "bar_touch_order": "open→较近极值→另一极值→close；零成交量不触发",
            "gap_fill_policy": "不假设已越过的目标价可以按目标价成交",
        },
        "first_bar": bars[0].time,
        "first_tradable_bar": next((b.time for b in bars if b.volume > 0), None),
        "last_bar": bars[-1].time,
        "final_base": state.base,
        "final_cash": round(state.cash, 2),
        "final_shares": shares,
        "final_avg_cost": round(avg_cost, 4),
        "final_price": last.close,
        "final_market_value": round(market_value, 2),
        "final_equity": round(equity, 2),
        "realized_pnl": round(state.realized_pnl, 2),
        "unrealized_pnl": round(unrealized, 2),
        "total_pnl": round(total_pnl, 2),
        "return_pct": round(total_pnl / cfg.initial_cash * 100, 4),
        "total_fees": round(state.total_fees, 2),
        "trigger_count": state.trigger_count,
        "buy_shares": state.buy_shares,
        "sell_shares": state.sell_shares,
        "net_shares": state.buy_shares - state.sell_shares,
        "buy_fills": sum(1 for f in state.fills if f.side == "buy"),
        "sell_fills": sum(1 for f in state.fills if f.side == "sell"),
        "max_drawdown_pct": round(state.max_drawdown * 100, 4),
        "halted": state.halted,
        "halt_reason": state.halt_reason,
        "verdict": "盈利" if total_pnl > 0 else ("持平" if abs(total_pnl) < 1e-6 else "亏损"),
        "note_vs_screenshot": (
            "截图「累计盈亏」通常只计已平仓网格差价；"
            "本回测总盈亏=已实现+浮动，更能反映单边下跌时的真实总账。"
        ),
    }


def write_fills_csv(path: Path, fills: list[Fill]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "time",
                "side",
                "price",
                "shares",
                "fee",
                "base_before",
                "base_after",
                "note",
            ],
        )
        writer.writeheader()
        for fill in fills:
            writer.writerow(asdict(fill))


def write_summary_json(path: Path, summary: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


def format_text_report(summary: dict) -> str:
    s = summary["strategy"]
    lines = [
        "=" * 64,
        "SPCX 固定历史窗口 · 百分比基准价网格回测",
        "=" * 64,
        f"标的: {summary['symbol']}",
        f"窗口: {summary['window']}  ({summary['period']}, session={s.get('session', 'all')}, bars={summary['bars']})",
        f"数据源: {summary['data_source']}",
        f"首根/首个可交易/末根: {summary['first_bar']} → "
        f"{summary['first_tradable_bar']} → {summary['last_bar']}",
        "",
        f"策略: 基准价 ±{s['pct_display']} 滚动网格",
        f"监控区间: [{s['lower']}, {s['upper']}]",
        f"每笔: {s['shares_per_fill']} 股 | 初始现金: {s['initial_cash']:,.0f} USD",
        f"佣金: {s['commission_rate']} 双边 | 同K顺序: {s['bar_touch_order']}",
        "",
    ]
    qa = summary.get("data_qa") or {}
    if qa:
        lines.extend(
            [
                f"行情QA: sessions={qa.get('sessions')}  "
                f"range=[{qa.get('min_low')}, {qa.get('max_high')}]  "
                f"zero_volume={qa.get('zero_volume_bars')}",
                "",
            ]
        )
    lines.extend(
        [
            f"触发次数: {summary['trigger_count']}",
            f"累计买入: {summary['buy_shares']} 股 ({summary['buy_fills']} 笔)",
            f"累计卖出: {summary['sell_shares']} 股 ({summary['sell_fills']} 笔)",
            f"净持仓:   {summary['net_shares']} 股",
            f"期末基准价: {summary['final_base']}",
            "",
            f"期末现金: {summary['final_cash']:,.2f}",
            f"期末持股: {summary['final_shares']} @ {summary['final_price']:.4f} "
            f"(均价 {summary['final_avg_cost']:.4f})",
            f"期末市值: {summary['final_market_value']:,.2f}",
            f"期末权益: {summary['final_equity']:,.2f}",
            "",
            f"已实现盈亏: {summary['realized_pnl']:,.2f}",
            f"浮动盈亏:   {summary['unrealized_pnl']:,.2f}",
            f"总盈亏:     {summary['total_pnl']:,.2f}  ({summary['return_pct']}%)",
            f"手续费:     {summary['total_fees']:,.2f}",
            f"最大回撤:   {summary['max_drawdown_pct']}%",
            f"停机: {summary['halted']}  {summary['halt_reason']}",
            "",
            f"结论: 【{summary['verdict']}】（总权益口径）",
            f"说明: {summary['note_vs_screenshot']}",
            "=" * 64,
        ]
    )
    return "\n".join(lines)
