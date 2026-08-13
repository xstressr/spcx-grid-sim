"""CLI。"""

from __future__ import annotations

import argparse

from spcx_grid_sim.config import GridConfig
from spcx_grid_sim.replay import run_replay
from spcx_grid_sim.report import format_text_report


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="SPCX 百分比基准价网格回测")
    p.add_argument("--start", default="2026-06-12")
    p.add_argument("--end", default="2026-07-14")
    p.add_argument("--lower", type=float, default=16.0)
    p.add_argument("--upper", type=float, default=1600.0)
    p.add_argument("--pct", type=float, default=0.005, help="触发百分比，默认 0.5%")
    p.add_argument("--shares", type=int, default=100)
    p.add_argument("--cash", type=float, default=2_000_000.0)
    p.add_argument("--period", default="5m", choices=["1m", "5m", "15m"])
    p.add_argument(
        "--session",
        default="all",
        choices=["all", "intraday"],
        help="all=含盘前盘后夜盘（默认）；intraday=仅常规盘",
    )
    p.add_argument("--refresh", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = GridConfig(
        start_date=args.start,
        end_date=args.end,
        lower=args.lower,
        upper=args.upper,
        pct=args.pct,
        shares_per_fill=args.shares,
        initial_cash=args.cash,
        period=args.period,
        session=args.session,
    )
    summary = run_replay(cfg, refresh=args.refresh)
    print(format_text_report(summary))
    print("\n输出文件:")
    for k, v in summary["output_files"].items():
        print(f"  - {k}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
