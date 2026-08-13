"""回放主循环。"""

from __future__ import annotations

from spcx_grid_sim.config import GridConfig
from spcx_grid_sim.data_longbridge import load_bars
from spcx_grid_sim.grid_engine import PctGridEngine
from spcx_grid_sim.report import (
    format_text_report,
    summarize,
    write_fills_csv,
    write_summary_json,
)


def run_replay(cfg: GridConfig | None = None, refresh: bool = False) -> dict:
    cfg = cfg or GridConfig()
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    cfg.output_dir.mkdir(parents=True, exist_ok=True)

    bars, source, qa = load_bars(cfg, refresh=refresh)
    engine = PctGridEngine(cfg)
    for bar in bars:
        engine.process_bar(bar)

    summary = summarize(cfg, engine.state, bars, source)
    summary["data_qa"] = qa
    summary["strategy"]["session"] = getattr(cfg, "session", "all")
    summary_path = cfg.output_dir / "summary.json"
    fills_path = cfg.output_dir / "fills.csv"
    text_path = cfg.output_dir / "report.txt"

    write_summary_json(summary_path, summary)
    write_fills_csv(fills_path, engine.state.fills)
    text = format_text_report(summary)
    text_path.write_text(text + "\n", encoding="utf-8")

    summary["output_files"] = {
        "summary_json": str(summary_path),
        "fills_csv": str(fills_path),
        "report_txt": str(text_path),
    }
    return summary
