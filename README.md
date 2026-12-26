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

## Five readers, six orders

Can we reproduce the volume discrepancy without aggregation? In Chromium we queried `SELECT v` three times per file in one worker. Four permutations returned incorrect values on every read of the old V2 files. The incorrect numbers can vary. Each of the other readers scanned each file once per run. We repeated the experiment in a fresh process. File hashes and per-read classifications agreed across runs.

Each cell counts files matching the original ordered UInt32 values on every read. The letters A, B and C stand for 0, 1500000000 and 3000000000. All files have three rows with identical min and max statistics. These statistics cannot distinguish the following outcomes.

| ZSTD writer | DuckDB 2.0.1 | PyArrow 26.0.1 | Polars 2.2.0 | DataFusion 56.0.0 | chDB-WASM 0.4.0 |
|---|---|---|---|---|---|
| DuckDB 2.0.1 V2 | 6/6 | 1/6 | 6/6 | 1/6 | 2/6 |
| DuckDB 2.0.1 V1 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| DuckDB 2.1.0.dev2612211253 V1 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| DuckDB 2.1.0.dev2612211253 V2 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| PyArrow 26.0.1 delta encoding | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |

On the first row, PyArrow and DataFusion accepted ABC and raised errors for the other orders. chDB-WASM returned the expected values for ABC and CBA and different values for ACB, BAC, BCA and CAB. This is a regression example for the [known writer defect](https://github.com/duckdb/duckdb/pull/30106). Rejecting invalid input is appropriate. A matching read does not establish format compliance. These six orders do not estimate prevalence or establish behavior in native ClickHouse. We used Chromium 159.0.8154.58 and ClickHouse 26.5.1.1 inside WASM.

Run from the repository root with uv, curl and Chromium. The script generates 30 small files and uses the verified npm archive from the preceding test. No stock data is needed. Expect exit 1 for disagreements. Check for a version header and 30 JSON records before interpreting the exit code. Each record contains the input, file SHA-256, encodings and all returned arrays or error excerpts.

```sh
uv run --with polars==2.2.0 --with datafusion==56.0.0 --with pyarrow==26.0.1 --with duckdb==2.0.1 --with playwright python tests/interop.py > interop.jsonl
```

For broader coverage see the [Apache corpus](https://github.com/apache/parquet-testing), [Apache compatibility discussion](https://github.com/apache/parquet-format/issues/441) and [Parquity providers](https://github.com/sovsparrow/parquity/blob/v0.2.0/docs/providers.md). This test adds an in-browser reader and repeated value checks to a narrowly scoped stock data regression.

## Native and browser readers

The incorrect values also appeared outside the browser. We tested the same 30 files as above, checking SHA-256 against the previous run and again in Chromium before registration. Each cell counts files. We ran the full matrix twice per clickhouse-local version, reading each file three times per reader per run. Every repeat gave the same classification. An error means an explicit rejection for miniblock width 33. A wrong value means a successful query returned different numbers even after accounting for order.

| Reader | Engine | Old V2 correct | Old V2 wrong values | Old V2 errors | Other files correct |
|---|---|---:|---:|---:|---:|
| DuckDB Python | 2.0.1 | 6 | 0 | 0 | 24/24 |
| DuckDB-WASM 1.32.0 | 1.4.3 | 6 | 0 | 0 | 24/24 |
| chDB-WASM 0.4.0 | 26.5.1.1 | 2 | 4 | 0 | 24/24 |
| clickhouse-local | 26.8.77.10 | 2 | 4 | 0 | 24/24 |
| clickhouse-local | 26.12.8.12 | 2 | 0 | 4 | 24/24 |
| chDB 4.6.0 with chdb-core 26.12.0 | 26.12.1.1 | 2 | 0 | 4 | 24/24 |

The affected orders were ACB, BAC, BCA and CAB. [ClickHouse 26.12.8.12 checks the width](https://github.com/ClickHouse/ClickHouse/blob/v26.12.8.12-stable/src/Processors/Formats/Impl/Parquet/Decoding.cpp#L1087-L1088). The versions differ across targets. This experiment cannot isolate a WASM effect or date the first change. Rejection prevents use of those values but does not repair a file. Regenerate affected data from a trusted source. A successful DuckDB read alone cannot establish interoperability.

### Repeat on Linux x86-64

Use uv with Python 3.12 and 3.14, Chromium on PATH, curl and a fresh working directory for assets. From this repository root, get the pinned [stock demo](https://github.com/alitrack/stocks-parquet-demo/tree/9d20ff355572e4a0a62c51a8dc74c6c79575e0e0) web assets. The script checks all seven local DuckDB assets before loading the bundled extension. No stock data or running server is required.

```sh
mkdir -p .cache/matrix
cd .cache/matrix
curl -fsSL https://codeload.github.com/alitrack/stocks-parquet-demo/tar.gz/9d20ff355572e4a0a62c51a8dc74c6c79575e0e0 -o demo.tgz
tar -xzf demo.tgz --strip-components=1 --wildcards '*/web/vendor/*' '*/web/extensions/*'
curl -fsSL https://registry.npmjs.org/@duckdb/duckdb-wasm/-/duckdb-wasm-1.32.0.tgz -o duck.tgz
tar -xzf duck.tgz -C web/vendor --strip-components=2 package/dist/duckdb-eh.wasm package/dist/duckdb-browser-eh.worker.js
cd ../..
```

Download the Linux amd64 `clickhouse-common-static` tarballs from [26.8.77.10](https://github.com/ClickHouse/ClickHouse/releases/tag/v26.8.77.10-lts) and [26.12.8.12](https://github.com/ClickHouse/ClickHouse/releases/tag/v26.12.8.12-stable). Verify the release digests and extract into separate directories. Run the command twice per binary, saving each run separately.

```sh
uv run --python 3.12 --with chdb==4.6.0 --with chdb-core==26.12.0 --with playwright --with duckdb==2.0.1 --with pyarrow==26.0.1 python tests/native_matrix.py .cache/matrix/web /path/to/usr/bin/clickhouse > run.jsonl
```

Each clickhouse-local query starts a new process. The other clients stay in the same Python process or browser workers for one run. Expect exit 1 because the script flags any disagreement or error. Inspect the version line and 30 records for completeness, expected arrays, SHA-256 and individual responses. The study used Chromium 159.0.8154.58. No timings were compared.

## Apache fixtures and list counts

A null list and an empty list can produce different SQL counts after a reader change. We selected 14 files (1,701 rows) for full ordered value comparison from [Apache parquet-testing](https://github.com/apache/parquet-testing/tree/dd09f3582a7aa86ad6cc6d8445972c845b7b9698/data), plus one separate timestamp range probe. This is a targeted sample, not a compliance score.

The five clients agreed with PyArrow 26.0.1 on 11 files including delta integers, five decimal representations, byte stream split floats, nullable integer pages, RLE booleans, a legacy list and an empty list. The delta integer reference also matched Apache's CSV. Decimal values were checked against 1 through 24. We compare numeric values, not physical schemas or floating-point bit patterns. Each client ran each query once in each of two runs with the same classifications.

DuckDB 2.0.1 and DuckDB-WASM (engine 1.4.3) matched the reference on all 14. ClickHouse local 26.12.8.12, chDB (26.12.1.1) and chDB-WASM (26.5.1.1) mapped null lists to empty arrays on `list_columns`, `nested_lists.snappy` and `datapage_v2.snappy`. This is a [documented ClickHouse choice](https://github.com/ClickHouse/ClickHouse/issues/132584#issuecomment-7094051798). Keep a separate presence flag before conversion if missing and empty have different meanings.

The tuples below give total rows, `COUNT(column)` and the number of empty arrays. Both DuckDB clients agreed, as did all three ClickHouse clients.

| Fixture and column | DuckDB | ClickHouse |
|---|---|---|
| `list_columns.utf8_list` | 3, 2, 0 | 3, 3, 1 |
| `datapage_v2.snappy.e` | 5, 3, 0 | 5, 5, 2 |
| `null_list.emptylist` | 1, 1, 1 | 1, 1, 1 |

The [legacy Spark INT96 file](https://github.com/apache/parquet-testing/blob/dd09f3582a7aa86ad6cc6d8445972c845b7b9698/data/int96_from_spark.md) includes years 9999 and 290000. The query reads all six rows. Only the third timestamp is scored (9999-12-31 03:00 UTC, 253402225200000000 epoch microseconds). DuckDB-WASM returned that value. Native DuckDB and all three ClickHouse clients raised range errors on the file. We make no claim about the last timestamp or which row triggered each error. The JSON output preserves all returned timestamps for inspection.

Use the preceding browser setup and the 26.12.8.12 binary. Run twice with distinct output paths. Each run should produce a version header and 18 records (15 value queries and three counts). Exit 1 flags any difference or error including the cases above. Check the individual records for unexpected failures. The script verifies fixture hashes and checks the bytes again in Chromium. It reports the first differing row per query.

```sh
curl -fsSL https://codeload.github.com/apache/parquet-testing/tar.gz/dd09f3582a7aa86ad6cc6d8445972c845b7b9698 -o .cache/matrix/apache.tgz
tar -xzf .cache/matrix/apache.tgz -C .cache/matrix --strip-components=1 --wildcards '*/data/*'
uv run --python 3.12 --with chdb==4.6.0 --with chdb-core==26.12.0 --with playwright --with duckdb==2.0.1 --with pyarrow==26.0.1 python tests/apache_matrix.py .cache/matrix/web /path/to/usr/bin/clickhouse .cache/matrix/data > apache.jsonl
```

## SQL migration checks

A left join produced the same three rows by count and the same total of 30, but different averages. Left keys 1 and 2 join to right rows (1, 10) and (1, 20). DuckDB leaves the missing value null. ClickHouse supplies zero for this non-nullable right column by default. This changes the denominator from two to three.

```sql
SELECT count(*), count(r.v), CAST(sum(r.v) AS BIGINT), avg(r.v)
FROM (SELECT 1 AS k UNION ALL SELECT 2 AS k) l
LEFT JOIN (SELECT 1 AS k, 10 AS v UNION ALL SELECT 1 AS k, 20 AS v) r
ON l.k = r.k
```

We used inline SQL to separate query behavior from Parquet decoding. On two runs of 14 hand-picked cases, eight default queries agreed across five clients. Six differed. For each difference we chose a target matching DuckDB's values and checked a ClickHouse variant against it.

| Case | DuckDB defaults | ClickHouse defaults | Tested ClickHouse change |
|---|---|---|---|
| Left join above | 3, 2, 30, 15 | 3, 3, 30, 10 | Append `SETTINGS join_use_nulls=1` |
| SUM on zero rows, non-nullable input | NULL | 0 | `sumOrNull(x)` |
| Round DOUBLE 2.5 | 3 | 2 | Use `DECIMAL(9,2)` for this literal |
| Round DOUBLE -2.5 | -3 | -2 | Use `DECIMAL(9,2)` for this literal |
| `DECIMAL(9,2)` 1.00 / 8.00 | 0.125 | 0.12 | `divideDecimal(toDecimal64('1.00',2),toDecimal64('8.00',2),3)` |
| First match of `([A-Z]+)[.]csv` on `IBM.csv` | IBM.csv | IBM | Capture the entire token with `([A-Z]+[.]csv)` |

The other cases cover all-null and mixed aggregates, decimal ties of both signs, null join keys, ascending null ordering and two instants around Shanghai midnight on leap day. The DuckDB date expression adds eight hours for those instants only. Numeric comparisons use small values and ignore result types. Choose precision, scale, rounding and missing-value semantics for your own application. These examples do not establish general translation rules.

Use the [native and browser setup](#native-and-browser-readers) and the 26.12.8.12 executable. Tested with DuckDB 2.0.1, DuckDB-WASM engine 1.4.3, chDB engine 26.12.1.1 and chDB-WASM engine 26.5.1.1 in Chromium 159.0.8154.58.

```sh
uv run --python 3.12 --with chdb==4.6.0 --with chdb-core==26.12.0 --with playwright --with duckdb==2.0.1 --with pyarrow==26.0.1 python tests/sql_semantics.py .cache/matrix/web /path/to/usr/bin/clickhouse > semantics.jsonl
```

Expect one version line and 20 query records including six reruns with explicit semantics. `match` checks the common target. `as_expected` checks each client's baseline for the original queries and the common target for every rewrite. Exit 0 means both the differences and the aligned results were reproduced. The script fails on client errors or unexpected values. In a negative control, changing the aligned join setting back to zero failed only that record and returned exit 1.
