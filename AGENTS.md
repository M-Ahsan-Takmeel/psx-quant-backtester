# Agent Operating Guidelines

## Environment
- OS: Debian Linux (Crostini, amd64)
- Python: Always use `.venv/bin/python` and `.venv/bin/pip`. Never install packages globally.

## Project Rules
- Follow `PRD.md` strictly for strategy logic, metrics, and output paths.
- Keep code modular: put Backtrader strategy logic in `strategy.py` and data loading, execution, benchmarking, and plotting in `backtest.py`.
- When loading data with `psxdata`, inspect the returned DataFrame columns and convert the `date` column to a sorted `DatetimeIndex` before passing it into `bt.feeds.PandasData`.
- Save the final 300 DPI chart to `output/tearsheet.png`.
- Always run `.venv/bin/python backtest.py` after writing or editing code to verify there are no runtime errors and that `output/tearsheet.png` is generated.
