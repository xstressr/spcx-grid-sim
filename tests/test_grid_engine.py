from __future__ import annotations

import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from spcx_grid_sim.config import GridConfig
from spcx_grid_sim.data_longbridge import Bar, qa_coverage
from spcx_grid_sim.grid_engine import Lot, PctGridEngine


def bar(*, time: str = "2026-06-12T15:50:00Z", open: float, high: float,
        low: float, close: float, volume: float) -> Bar:
    return Bar(
        time=time,
        open=open,
        high=high,
        low=low,
        close=close,
        volume=volume,
        session="Intraday",
    )


class GridEngineTests(unittest.TestCase):
    def config(self, **overrides: object) -> GridConfig:
        values = {
            "lower": 1.0,
            "upper": 1_000.0,
            "pct": 0.05,
            "shares_per_fill": 1,
            "initial_cash": 1_000_000.0,
            "commission_rate": 0.0,
        }
        values.update(overrides)
        return GridConfig(**values)

    def test_zero_volume_bar_does_not_initialize_or_fill(self) -> None:
        engine = PctGridEngine(self.config())
        engine.process_bar(bar(open=100, high=100, low=100, close=100, volume=0))

        self.assertIsNone(engine.state.base)
        self.assertEqual(engine.state.fills, [])

    def test_data_qa_identifies_first_tradable_bar(self) -> None:
        placeholder = bar(
            time="2026-06-12T04:00:00Z",
            open=100,
            high=100,
            low=100,
            close=100,
            volume=0,
        )
        first_trade = bar(
            time="2026-06-12T15:50:00Z",
            open=90,
            high=110,
            low=80,
            close=100,
            volume=1_000,
        )

        qa = qa_coverage([placeholder, first_trade])

        self.assertEqual(qa["zero_volume_bars"], 1)
        self.assertEqual(qa["first_tradable"], first_trade.time)

    def test_first_tradable_bar_initializes_from_open(self) -> None:
        engine = PctGridEngine(self.config())
        first = bar(open=100, high=104, low=99, close=102, volume=1_000)
        engine.process_bar(first)

        self.assertEqual(engine.state.base, 100)
        self.assertEqual(engine.state.fills, [])

    def test_gap_does_not_create_fills_below_bar_low(self) -> None:
        engine = PctGridEngine(self.config(pct=0.01))
        engine.state.base = 90.0
        engine.state.lots = [Lot(shares=100, buy_price=80.0)]
        current = bar(open=100, high=105, low=98, close=103, volume=10_000)

        engine.process_bar(current)

        self.assertTrue(all(current.low <= f.price <= current.high for f in engine.state.fills))
        self.assertFalse(any(f.price < current.low for f in engine.state.fills))

    def test_every_fill_stays_inside_bar_range(self) -> None:
        engine = PctGridEngine(self.config(pct=0.01))
        current = bar(open=100, high=110, low=90, close=102, volume=100_000)
        engine.process_bar(current)

        self.assertGreater(len(engine.state.fills), 0)
        self.assertTrue(all(current.low <= f.price <= current.high for f in engine.state.fills))

    def test_invalid_config_fails_fast(self) -> None:
        with self.assertRaises(ValueError):
            self.config(pct=0)
        with self.assertRaises(ValueError):
            self.config(lower=10, upper=10)

    def test_realized_pnl_includes_both_sides_fees(self) -> None:
        engine = PctGridEngine(
            self.config(pct=0.1, shares_per_fill=1, commission_rate=0.01)
        )
        engine._buy(bar(open=100, high=100, low=100, close=100, volume=10), 100)
        engine._sell(bar(open=110, high=110, low=110, close=110, volume=10), 110)

        self.assertAlmostEqual(engine.state.realized_pnl, 10 - 1 - 1.1)


if __name__ == "__main__":
    unittest.main()
