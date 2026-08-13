# SPCX 百分比基准价网格回测

按券商截图策略回放 `SPCX.US` 在固定窗口 `2026-06-12 ~ 2026-07-14` 的网格交易。

## 策略

| 项 | 值 |
|----|----|
| 监控区间 | 16 – 1600 |
| 触发 | 相对基准价上涨 / 下跌各 **0.5%** |
| 每笔 | 100 股（可改） |
| 初始现金 | 2,000,000 USD |
| K 线 | 5 分钟 **含盘前/盘后/夜盘**（`--session all`） |
| 同 K 路径代理 | `open → 较近极值 → 另一极值 → close` |

成交后更新基准价；总账 = 已实现 + 浮动（不同于截图「累计盈亏」常只计已平仓差价）。

> 注意：若只用常规盘（`intraday`），会漏掉延长时段成交，触发次数与盈亏会被**系统性低估**。

> [!warning]
> OHLC 不能恢复真实逐笔路径。本模拟器会拒绝零成交量占位 K 线，不会把已在开段前越过的目标价伪装成目标价成交；它仍是教学用 bar-path 模型，不是券商撮合复刻。

## 运行

```bash
cd /Users/jimmy/Projects/github/xstress/spcx-grid-sim
uv sync
uv run python scripts/run_ipo_to_now.py --refresh
```

可调参数：`--shares` `--cash` `--pct` `--period 1m|5m|15m` `--session all|intraday`。
