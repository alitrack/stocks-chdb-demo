"""Check ordered UInt32 values. Exit 1 on any disagreement, including known cases."""

import hashlib
import itertools
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

OLD = "2.0.1"
FIX = "2.1.0.dev2612211253"
CASES = list(itertools.permutations((0, 1500000000, 3000000000)))


def write(folder, version):
    import duckdb
    import pyarrow as pa
    import pyarrow.parquet as pq

    if duckdb.__version__ != version:
        raise RuntimeError(version)
    c = duckdb.connect()
    for i, values in enumerate(CASES):
        t = pa.table({"v": pa.array(values, type=pa.uint32())})
        c.register("src", t)
        for fmt in ["v1", "v2"]:
            c.execute(
                f"copy src to ? (format parquet, parquet_version {fmt}, compression zstd)",
                [str(folder / f"{version}-{fmt}-{i}.parquet")],
            )
        if version == OLD:
            pq.write_table(
                t,
                folder / f"arrow-{i}.parquet",
                compression="zstd",
                use_dictionary=False,
                column_encoding="DELTA_BINARY_PACKED",
            )


def read(folder):
    import functools
    import shutil
    from http.server import ThreadingHTTPServer
    from threading import Thread

    import datafusion
    import duckdb
    import polars
    import pyarrow
    import pyarrow.parquet as pq
    from parquet_roundtrip import Quiet, prepare_vendor
    from playwright.sync_api import sync_playwright

    prepare_vendor(folder)
    c = duckdb.connect()
    ctx = datafusion.SessionContext()
    if duckdb.__version__ != OLD:
        raise RuntimeError("Pin reader to " + OLD)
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
        ch = page.evaluate("""async()=>{
   const {AsyncChdb}=await import('./vendor/index.js');
   window.db=await AsyncChdb.create({moduleUrl:location.origin+'/vendor/st/chdb.mjs',wasmUrl:location.origin+'/vendor/st/chdb.wasm'});
   return (await db.query('SELECT version()','TSV')).text().trim();
  }""")
        print(
            json.dumps(
                {
                    "versions": {
                        m.__name__: m.__version__
                        for m in [duckdb, pyarrow, polars, datafusion]
                    }
                    | {
                        "chromium": browser.version,
                        "clickhouse": ch,
                        "chdb-wasm": "0.4.0",
                    }
                }
            )
        )

        def wasm(name):
            return page.evaluate(
                """async name=>{
    const r=await fetch(name); if(!r.ok)throw Error(name);
    await db.putFile('/'+name,new Uint8Array(await r.arrayBuffer()));
    const results=[];
    for(let i=0;i<3;i++){
     try{const q=await db.query(`SELECT v FROM file('/${name}','Parquet') SETTINGS max_threads=1`,'TSV');
     results.push(q.text().trimEnd().split('\\n').map(x=>/^\\d+$/.test(x)?Number(x):x));}
     catch(e){results.push({error:String(e).slice(0,240)});}
    }return results;
   }""",
                name,
            )

        for group in [OLD + "-v1", FIX + "-v1", "arrow", FIX + "-v2", OLD + "-v2"]:
            for i, values in enumerate(CASES):
                path = folder / f"{group}-{i}.parquet"
                col = pq.ParquetFile(path).metadata.row_group(0).column(0)
                encoding = "PLAIN" if group.endswith("v1") else "DELTA_BINARY_PACKED"
                if encoding not in col.encodings or (
                    col.statistics.min,
                    col.statistics.max,
                    col.num_values,
                ) != (min(values), max(values), len(values)):
                    raise ValueError(path.name)
                readers = {
                    "duckdb": lambda path: [
                        x[0]
                        for x in c.execute(
                            "select v from read_parquet(?)", [str(path)]
                        ).fetchall()
                    ],
                    "arrow": lambda path: pq.read_table(path)["v"].to_pylist(),
                    "polars": lambda path: polars.read_parquet(path, use_pyarrow=False)[
                        "v"
                    ].to_list(),
                    "datafusion": lambda path: [
                        v
                        for batch in ctx.read_parquet(str(path)).collect()
                        for v in batch.column(0).to_pylist()
                    ],
                }
                outcomes = {}
                for name, fn in readers.items():
                    try:
                        outcomes[name] = [fn(path)]
                    except Exception as e:  # noqa: BLE001 - reader failures are recorded and fail the run
                        outcomes[name] = [
                            {"error": str(e).replace(str(folder), "<tmp>")[:240]}
                        ]
                outcomes["wasm"] = wasm(path.name)
                for runs in outcomes.values():
                    if any(row != list(values) for row in runs):
                        failed = True
                print(
                    json.dumps(
                        {
                            "group": group,
                            "case": i,
                            "expected": values,
                            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                            "encoding": col.encodings,
                            "results": outcomes,
                        }
                    ),
                    flush=True,
                )
        browser.close()
        server.shutdown()
    return int(failed)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "write":
        write(Path(sys.argv[2]), sys.argv[3])
    else:
        with TemporaryDirectory() as tmp:
            for version in [OLD, FIX]:
                subprocess.run(
                    [
                        "uv",
                        "run",
                        "--no-project",
                        "--with",
                        "duckdb==" + version,
                        "--with",
                        "pyarrow==26.0.1",
                        "python",
                        __file__,
                        "write",
                        tmp,
                        version,
                    ],
                    check=True,
                )
            raise SystemExit(read(Path(tmp)))
