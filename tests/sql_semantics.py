"""Small SQL migration contracts. Run from the repository root with the P3 environment."""

import argparse
import functools
import hashlib
import json
import shutil
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import chdb
import duckdb
from native_matrix import ASSETS, local, setup
from parquet_roundtrip import Quiet, prepare_vendor
from playwright.sync_api import sync_playwright


def cases():
    # name, target row, DuckDB SQL, ClickHouse SQL, optional revised ClickHouse SQL
    yield (
        "all-null",
        [1, 0, None, None],
        "SELECT count(*),count(x),sum(x),avg(x) FROM (SELECT NULL::INTEGER x)",
        "SELECT count(),count(x),sum(x),avg(x) FROM (SELECT CAST(NULL AS Nullable(Int32)) x)",
        None,
    )
    empty = " FROM (SELECT 1 AS x) t WHERE 1=0"
    yield (
        "empty-sum",
        [0, None],
        "SELECT count(*),sum(x)" + empty,
        "SELECT count(),sum(x)" + empty,
        "SELECT count(),sumOrNull(x)" + empty,
    )
    yield (
        "mixed-null",
        [3, 2, 4, 2],
        "SELECT count(*),count(x),CAST(sum(x) AS BIGINT),avg(x) FROM (VALUES(1),(NULL),(3)) t(x)",
        "SELECT count(),count(x),sum(x),avg(x) FROM (SELECT arrayJoin([1,NULL,3]) x)",
        None,
    )
    for item, raw, want in [("positive", "2.50", 3), ("negative", "-2.50", -3)]:
        sql = f"SELECT CAST(round(CAST('{raw}' AS DECIMAL(9,2)),0) AS BIGINT)"
        yield "decimal-" + item, [want], sql, sql, None
    for sign in [1, -1]:
        sql = f"SELECT round(CAST('{sign * 2}.5' AS DOUBLE),0)"
        yield (
            "float-positive" if sign == 1 else "float-negative",
            [3 * sign],
            sql,
            sql,
            sql.replace("DOUBLE", "DECIMAL(9,2)"),
        )
    yield (
        "decimal-division",
        [0.125],
        "SELECT CAST('1.00' AS DECIMAL(9,2))/CAST('8.00' AS DECIMAL(9,2))",
        "SELECT CAST('1.00' AS DECIMAL(9,2))/CAST('8.00' AS DECIMAL(9,2))",
        "SELECT divideDecimal(toDecimal64('1.00',2),toDecimal64('8.00',2),3)",
    )
    join = "SELECT count(*),count(r.v),CAST(sum(r.v) AS BIGINT),avg(r.v) FROM (SELECT 1 AS k UNION ALL SELECT 2 AS k) l LEFT JOIN (SELECT 1 AS k,10 AS v UNION ALL SELECT 1 AS k,20 AS v) r ON l.k=r.k"
    yield "left-join", [3, 2, 30, 15], join, join, join + " SETTINGS join_use_nulls=1"
    yield (
        "null-key",
        [0],
        "SELECT count(*) FROM (SELECT NULL::INTEGER k) l INNER JOIN (SELECT NULL::INTEGER k) r ON l.k=r.k",
        "SELECT count() FROM (SELECT CAST(NULL AS Nullable(Int32)) k) l INNER JOIN (SELECT CAST(NULL AS Nullable(Int32)) k) r ON l.k=r.k",
        None,
    )
    for hour, minute, date in [(15, 59, "2024-02-29"), (16, 0, "2024-03-01")]:
        ts = f"2024-02-29 {hour:02}:{minute:02}:00"
        yield (
            "utc-plus-eight-" + str(hour),
            [date],
            f"SELECT CAST(CAST(TIMESTAMP '{ts}'+INTERVAL 8 HOUR AS DATE) AS VARCHAR)",
            f"SELECT toString(toDate(toDateTime('{ts}','UTC'),'Asia/Shanghai'))",
            None,
        )
    yield (
        "regex-group",
        ["IBM.csv"],
        "SELECT regexp_extract('IBM.csv','([A-Z]+)[.]csv')",
        "SELECT extract('IBM.csv','([A-Z]+)[.]csv')",
        "SELECT extract('IBM.csv','([A-Z]+[.]csv)')",
    )
    yield (
        "null-sort",
        ["a"],
        "SELECT coalesce(x,'missing') FROM (VALUES(NULL),('a')) t(x) ORDER BY x LIMIT 1",
        "SELECT coalesce(x,'missing') FROM (SELECT arrayJoin([NULL,'a']) AS x) ORDER BY x LIMIT 1",
        None,
    )


# Pin the observed defaults separately so an unexpected change cannot pass.
DEFAULTS = {
    "empty-sum": [0, 0],
    "float-positive": [2],
    "float-negative": [-2],
    "decimal-division": [0.12],
    "left-join": [3, 3, 30, 10],
    "regex-group": ["IBM"],
}


def same(row, target):
    return row == target and not any(isinstance(x, bool) for x in row)


def decode(raw):
    rows = [json.loads(line) for line in raw.splitlines()]
    if len(rows) != 1:
        raise ValueError(rows)
    return rows[0]


def run(args, folder):
    prepare_vendor(folder)
    for name, digest in ASSETS.items():
        data = (args.web / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(name)
        path = folder / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
    click = functools.partial(local, args.clickhouse.resolve(), folder)
    con = duckdb.connect()
    with (
        ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Quiet, directory=str(folder))
        ) as server,
        sync_playwright() as pw,
    ):
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page()
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        print(
            json.dumps(
                {
                    "versions": setup(page)
                    | {
                        "local": click("select version()").strip(),
                        "chdb": str(chdb.query("select version()", "TSV")).strip(),
                        "duck": duckdb.__version__,
                        "chromium": browser.version,
                    }
                }
            )
        )

        def duck(sql):
            rows = con.execute(sql).fetchall()
            if len(rows) != 1:
                raise ValueError(rows)
            return list(rows[0])

        def web(sql):
            return page.evaluate(
                """async sql=>{const t=await c.query(sql);if(t.numRows!==1)throw Error('row count');return Array.from({length:t.numCols},(_,j)=>{let v=t.getChildAt(j).get(0);return typeof v==='bigint'?Number(v):v})}""",
                sql,
            )

        clients = {
            "duck": duck,
            "duck-wasm": web,
            "local": lambda q: decode(click(q, fmt="JSONCompactEachRow")),
            "chdb": lambda q: decode(str(chdb.query(q, "JSONCompactEachRow"))),
            "ch-wasm": lambda q: decode(
                page.evaluate(
                    "async sql=>(await ch.query(sql,'JSONCompactEachRow')).text()", q
                )
            ),
        }
        failed = False
        suite = list(cases())
        if (
            len({x[0] for x in suite}) != 14
            or len(suite) != 14
            or {x[0] for x in suite if x[4]} != set(DEFAULTS)
        ):
            raise ValueError("Incomplete suite")
        for name, want, d, h, fix in suite:
            for phase, sql in [("default", h)] + ([("aligned", fix)] if fix else []):
                out = {}
                sql += (
                    (", " if " SETTINGS " in sql else " SETTINGS ")
                    + "output_format_json_quote_64bit_integers=0,output_format_json_quote_denormals=1"
                )
                for key, fn in clients.items():
                    try:
                        out[key] = fn(d if key.startswith("duck") else sql)
                    except Exception as e:  # noqa: BLE001 - retain and fail client errors
                        out[key] = {"error": str(e)}
                        failed = True
                match = all(same(v, want) for v in out.values())
                valid = set(out) == {
                    "duck",
                    "duck-wasm",
                    "chdb",
                    "ch-wasm",
                    "local",
                } and all(
                    same(
                        v,
                        DEFAULTS[name]
                        if phase == "default" and fix and not k.startswith("duck")
                        else want,
                    )
                    for k, v in out.items()
                )
                failed |= not valid
                print(
                    json.dumps(
                        {
                            "case": name,
                            "phase": phase,
                            "target": want,
                            "results": out,
                            "match": match,
                            "as_expected": valid,
                            "duck_sql": d,
                            "clickhouse_sql": sql,
                        },
                        default=str,
                    ),
                    flush=True,
                )
        browser.close()
        server.shutdown()
    return int(failed)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("web", type=Path)
    p.add_argument("clickhouse", type=Path)
    with TemporaryDirectory() as tmp:
        sys.exit(run(p.parse_args(), Path(tmp)))
