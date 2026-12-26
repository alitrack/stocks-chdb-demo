"""Compare selected Apache fixtures. A mismatch or query error exits 1."""

import argparse
import csv
import functools
import hashlib
import json
import shutil
import sys
from decimal import Decimal
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import chdb
import duckdb
import pyarrow
import pyarrow.parquet as pq
from native_matrix import ASSETS, local, setup
from parquet_roundtrip import Quiet, prepare_vendor
from playwright.sync_api import sync_playwright

FILES = {
    "delta_binary_packed.parquet": "d1c2173fe97255959e3d087b3fa5b7b5c27b2aac135337b2896772d7bbdc31b4",
    "int32_decimal.parquet": "3441daea2c44032a78a3615b82373f34575ba7d820541e821f86d8cc143653f9",
    "int64_decimal.parquet": "e24dcf95589ee230636e228ad75aa0496eca7e8f97339d9bb6ec5c8f7ab0ef56",
    "byte_array_decimal.parquet": "9e3ccb253adc5881521b952f7b621954551df1e48dfda19e9b02126aca9b127d",
    "fixed_length_decimal.parquet": "67e61d18ecca6027731faf397c5981b29d863f9eef68e3644501588663e1bfd2",
    "fixed_length_decimal_legacy.parquet": "323ff9d3379903d528cbf7b00f93e4598ed71d39aa6eeff3d322fff541c1fb2a",
    "byte_stream_split.zstd.parquet": "64df58cf9a13672749cf8c852840553301f48cc45604c68b62ea8dc9437671b5",
    "old_list_structure.parquet": "065b336c65885ab9dfd97cf85ce39a45488ed12d0183917db0a11621b0711e3b",
    "null_list.parquet": "e64a64ff130c8dff64a6bc41480c51c87918d5e63bc75167b58524aa0fa01496",
    "list_columns.parquet": "5988ab91b6cb7efa7bf6a77f789b40929212280519be6c9daad56e01d5ceb218",
    "nested_lists.snappy.parquet": "2cb2cc0564486a28550429a8b6d0907bbb41e138546797bc91a4ebd850edd5a5",
    "int32_with_null_pages.parquet": "392046fe71c7bdf7ea59e258596b5e6919f01f65f702a27ca56d8763d2e9f9b7",
    "rle_boolean_encoding.parquet": "585e22b54c482befc54fc6caaea5efce788f1d0737505c2d8b121da8ac0c7d76",
    "datapage_v2.snappy.parquet": "44f29191b5fa8cfe0ab848495bd8ef89344ac0d8f87b3dff12e267631e2b5c03",
    "int96_from_spark.parquet": "e769aaa996dee57f1104470dcce16d6871cd720d314c13361db16bf9e49f5c97",
    "delta_binary_packed_expect.csv": "9384cc177b54ca364ffdf1e4d0390acddc55f42a0e149300934c70b4946c444b",
}


def reference(name, path):
    t = pq.read_table(path, coerce_int96_timestamp_unit="us")
    if name == "int96_from_spark":
        # Only the third row is scored (Spark source has an explicit UTC offset).
        # Verify row count before selecting it. Avoid Python datetime for distant dates.
        if len(t) != 6 or t[0].cast("int64")[2].as_py() != 253402225200000000:
            raise ValueError(name)
        return [[253402225200000000]]
    rows = [list(r.values()) for r in t.to_pylist()]
    if name == "delta_binary_packed":
        with path.with_name(name + "_expect.csv").open() as f:
            reader = csv.reader(f)
            if next(reader) != t.column_names or rows != [
                list(map(int, r)) for r in reader
            ]:
                raise ValueError(name)
    if "decimal" in name:
        if rows != [[Decimal(i)] for i in range(1, 25)]:
            raise ValueError(name)
        return [[str(r[0])] for r in rows]
    return rows


def queries(name):
    d = h = "*"
    if "decimal" in name:
        d = "cast(value as varchar)"
        h = "toString(value)"
    if name == "byte_stream_split.zstd":
        h = "toFloat64(f32),f64"
    if name == "int96_from_spark":
        d = "epoch_us(a)"
        h = "toUnixTimestamp64Micro(a)"
    yield "values", d, h
    col = {
        "list_columns": "utf8_list",
        "datapage_v2.snappy": "e",
        "null_list": "emptylist",
    }.get(name)
    if col:
        yield (
            "counts",
            f"count(*),count({col}),count(*) filter(where len({col})=0)",
            f"count(),count({col}),countIf(empty({col}))",
        )


def compare(rows, expected):
    if len(rows) != len(expected):
        return {"length": len(rows)}
    for i, (a, b) in enumerate(zip(rows, expected, strict=True)):
        if a != b or any(
            isinstance(x, bool) != isinstance(y, bool)
            for x, y in zip(a, b, strict=True)
        ):
            return {"row": i, "actual": a, "expected": b}
    return "match"


def run(args, folder):
    prepare_vendor(folder)
    for src, manifest in [(args.web, ASSETS), (args.data, FILES)]:
        for name, digest in manifest.items():
            buf = (src / name).read_bytes()
            if hashlib.sha256(buf).hexdigest() != digest:
                raise ValueError(name)
            dest = folder / name
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.write_bytes(buf)
    click = functools.partial(local, args.clickhouse.resolve(), folder)
    con = duckdb.connect()
    con.execute("set threads=1")
    failed = False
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
                        "arrow": pyarrow.__version__,
                        "duck": duckdb.__version__,
                        "chromium": browser.version,
                    }
                }
            )
        )
        for file, sha in FILES.items():
            if not file.endswith(".parquet"):
                continue
            path = folder / file
            name = path.stem
            ref = reference(name, path)
            page.evaluate(
                """async ([f,sha])=>{
    const b=new Uint8Array(await (await fetch(f)).arrayBuffer());
    if(Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('')!==sha)throw Error(f);
    await db.registerFileBuffer(f,b.slice());await ch.putFile('/'+f,b.slice());
   }""",
                [file, sha],
            )
            for kind, d, h in queries(name):
                expected = ref
                if kind == "counts":
                    expected = [
                        [
                            len(ref),
                            sum(r[-1] is not None for r in ref),
                            sum(r[-1] == [] for r in ref),
                        ]
                    ]
                ds = f"select {d} from read_parquet('{file}')"
                hs = f"select {h} from file('{file}','Parquet') settings max_threads=1,output_format_json_quote_64bit_integers=0 FORMAT JSONCompactEachRow"
                outcomes = {}
                timestamps = {}
                for key in ["duck", "duck-wasm", "local", "chdb", "ch-wasm"]:
                    try:
                        if key == "duck":
                            rows = [
                                list(x)
                                for x in con.execute(
                                    ds.replace(file, str(path).replace("'", "''"))
                                ).fetchall()
                            ]
                        elif key == "duck-wasm":
                            text = page.evaluate(
                                """async sql=>{
       function cv(x){if(x===null)return 'null';if(typeof x==='bigint')return String(x);if(typeof x==='object')return '['+Array.from(x,cv).join(',')+']';return JSON.stringify(x)}
       const t=await c.query(sql);return Array.from({length:t.numRows},(_,i)=>'['+Array.from({length:t.numCols},(_,j)=>cv(t.getChildAt(j).get(i))).join(',')+']')
       }""",
                                ds,
                            )
                            rows = [json.loads(x) for x in text]
                        else:
                            if key == "local":
                                raw = local(
                                    args.clickhouse.resolve(),
                                    folder,
                                    hs,
                                    "JSONCompactEachRow",
                                )
                            elif key == "chdb":
                                raw = str(
                                    chdb.query(
                                        hs.replace(file, str(path).replace("'", "''")),
                                        "JSONCompactEachRow",
                                    )
                                )
                            else:
                                raw = page.evaluate(
                                    "async sql=>(await ch.query(sql,'JSONCompactEachRow')).text()",
                                    hs.replace(file, "/" + file),
                                )
                            rows = [json.loads(x) for x in raw.splitlines()]
                        if "decimal" in name:
                            rows = [[Decimal(x[0])] for x in rows]
                            expected = [[Decimal(x[0])] for x in ref]
                        if name == "int96_from_spark":
                            if len(rows) != 6:
                                raise ValueError(
                                    f"Expected six timestamps, got {len(rows)}"
                                )
                            timestamps[key] = rows
                            rows = rows[2:3]
                        outcomes[key] = compare(rows, expected)
                    except Exception as e:  # noqa: BLE001 - report and fail on client errors
                        outcomes[key] = {"error": str(e).replace(str(folder), "<tmp>")}
                failed |= any(x != "match" for x in outcomes.values())
                print(
                    json.dumps(
                        {
                            "file": file,
                            "kind": kind,
                            "rows_compared": len(expected),
                            "timestamps_us": timestamps,
                            "counts_reference": expected if kind == "counts" else None,
                            "results": outcomes,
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
    for arg in ("web", "clickhouse", "data"):
        p.add_argument(arg, type=Path)
    with TemporaryDirectory() as tmp:
        sys.exit(run(p.parse_args(), Path(tmp)))
