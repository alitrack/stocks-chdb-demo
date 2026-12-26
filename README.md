# Stocks in the browser with chDB-WASM

[Try it](https://alitrack.github.io/stocks-chdb-demo/) · [中文演示](https://alitrack.github.io/stocks-chdb-demo/?lang=zh) · [Compare](https://alitrack.github.io/stocks-vortex-demo/compare.html)

Run 14 stock queries in a single browser worker using [chDB-WASM 0.4.0](https://github.com/chdb-io/chdb-core/tree/main/packages/chdb-wasm). Start with IBM weekly prices (Q01). Q05 takes a ticker and trading date. For Q07, compare the initial scan with a second click in the same tab. J1 joins on symbol across all dates and can take substantial time and memory. Use desktop Chromium with Memory64. No database server or runtime CDN is required.

The first click loads a 158,095,894-byte uncompressed WASM binary. The app verifies and caches downloaded Parquet files by SHA-256, copies them to the worker filesystem and binds only the selected files via SQL common table expressions. Reloading discards the worker. Cache Storage can survive reloads subject to browser quota. Serve over HTTPS or localhost.

## Data and comparison limits

The [eight ClickHouse examples](https://trillionrows.com/dataset/stocks) use Andy Pavlo’s historical US stock collection. This demo adapts those questions plus A1–A5 and J1 from [stocks-parquet-demo](https://github.com/alitrack/stocks-parquet-demo/tree/9d20ff355572e4a0a62c51a8dc74c6c79575e0e0), including its UI and point lookup code. The five tables contain 43,360,773 rows. Historical data is unadjusted. Cumulative volume sums do not represent turnover.

The build uses the pinned v2-data release. Daily files are unchanged. On the original intraday Parquet V2 files, A4 repeatedly returned the right count with varying volume sums in our chDB-WASM run. We rewrite intraday files and their point projections with Parquet V1 and check the full shards row by row before publishing. This changes the byte budget and prevents an engine-only comparison. The [three-row regression test](#parquet-writer-regression) isolates a DuckDB writer issue. The reason chDB returns varying sums on affected files remains open. A4 also checks its result at runtime. The expected count is 23,892,137 and the raw volume sum is 28,454,305,439,907.

Q01 uses Date32 arithmetic for the week beginning in 1969. Average prices use explicit scaling for rounding. Decimal price columns are exported in dollars. The legacy browser CSVs store some raw decimals as integer thousandths. `tests/verify.py` converts those named fields in `--legacy` mode, normalizes decimal notation and compares headers and sorted rows with multiplicity. It does not check display order. The expected digests come from the Parquet browser exports, cross-checked against Vortex. Equal row counts alone are insufficient.

## Reproduce

Use Python 3.12+ and [uv](https://docs.astral.sh/uv/). The asset script checks both archive hashes before extraction. The WASM package license is served at `vendor/LICENSE`.

```sh
python3 scripts/assets.py
uv run --with duckdb==2.0.1 python scripts/points.py
python3 -m http.server 8080 --directory web
```

In another terminal, set the Chromium path for your installation and choose an empty output directory per session.

```sh
uv run --with playwright --with psutil python tests/browser.py web .cache/run1 --browser /snap/bin/chromium --lang en
python3 tests/verify.py .cache/run1
```

The harness uses a loopback server and records 22 clicks including two joins and a page reload. Wall time starts before the click and ends when the button is enabled again. CSV downloads and navigation are excluded. Byte counts cover requested market data only. Browser process RSS sums can count shared memory multiple times.
## Parquet writer regression

Three unsigned 32-bit values reproduce the A4 discrepancy without stocks, joins or a filter. The input is `0, 3000000000, 0`. Every query should return three rows counted and a sum of 3000000000. The test reads each file back with DuckDB and PyArrow, then runs the same aggregate five times per file in the official single-threaded chDB-WASM 0.4.0 package.

Run from the repository root with `uv`, `curl` and desktop `chromium` on PATH. The test uses the pinned npm archive from `.cache/ch.tgz` or downloads it into a temporary directory. It needs no stock data. Run the two commands separately. The first reproduced the disagreement (exit 1), the second passed (exit 0).

```sh
uv run --with duckdb==2.0.1 --with pyarrow==26.0.1 --with playwright python tests/parquet_roundtrip.py
uv run --with duckdb==2.1.0.dev2612211253 --with pyarrow==26.0.1 --with playwright python tests/parquet_roundtrip.py
```

| Writer and encoding | PyArrow 26.0.1 | chDB-WASM in Chromium 159 |
|---|---|---|
| DuckDB 2.0.1 V1, plain | Exact | Correct |
| PyArrow, delta binary packed | Exact | Correct |
| DuckDB 2.0.1 V2, delta binary packed | InitBlock EOF | Correct count, varying wrong sums in our run |
| DuckDB dev build 168f583e39 V2, delta binary packed | Exact | Correct |

[DuckDB issue 27454](https://github.com/duckdb/duckdb/issues/27454) documents the writer computing deltas with the wrong integer width. [PR 30106](https://github.com/duckdb/duckdb/pull/30106) corrects the arithmetic for physical INT32 columns. The tested development build contains that fix. The writer change applies when creating new files. Existing files still need regeneration.

In a separate check of the 12 original intraday shards written by DuckDB 2.0.1, PyArrow failed on 9 of 439 volume row groups. Those were exactly the groups whose maximum exceeded 2147483647. This observation alone is not a general failure criterion. Rewriting the verified V1 data as V2 with the development build preserved all 28,386,526 rows in order, allowed PyArrow to read every volume group and yielded the expected A4 count and sum on five consecutive browser runs. The published demo keeps the V1 workaround and its original benchmark results.
