"""Compare normal SQL results with three Parquet files. Exit 1 on disagreement."""

import functools
import hashlib
import json
import shutil
import subprocess
import tarfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
VALUES = [0, 3000000000, 0]


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def prepare_vendor(folder):
    (folder / "index.html").write_text("<title>Parquet check</title>")
    archive = ROOT / ".cache/ch.tgz"
    if not archive.exists():
        archive = folder / "ch.tgz"
        subprocess.run(
            [
                "curl",
                "-fsSL",
                "--retry",
                "3",
                "https://registry.npmjs.org/chdb-wasm/-/chdb-wasm-0.4.0.tgz",
                "-o",
                str(archive),
            ],
            check=True,
        )
    if (
        hashlib.sha256(archive.read_bytes()).hexdigest()
        != "c49f7af6133bf9eaaadcd6cf7edae63692789846db6f9fc48a30d7a181cf2401"
    ):
        raise ValueError("Wrong chdb-wasm archive")
    with tarfile.open(archive) as tar:
        for file in [
            "index.js",
            "async.js",
            "platform.js",
            "bindings.js",
            "worker.js",
            "status.js",
            "st/chdb.mjs",
            "st/chdb.wasm",
        ]:
            dest = folder / "vendor" / file
            dest.parent.mkdir(parents=True, exist_ok=True)
            stream = tar.extractfile("package/dist/" + file)
            if stream is None:
                raise ValueError(file)
            with stream:
                dest.write_bytes(stream.read())


def main(folder):
    prepare_vendor(folder)
    conn = duckdb.connect()
    print(
        "DuckDB", conn.execute("pragma version").fetchone(), "PyArrow", pa.__version__
    )
    table = pa.table({"v": pa.array(VALUES, type=pa.uint32())})
    conn.register("input_rows", table)
    for version in ("v1", "v2"):
        conn.execute(
            f"COPY input_rows TO ? (FORMAT parquet, PARQUET_VERSION {version}, COMPRESSION zstd)",
            [str(folder / f"{version}.parquet")],
        )
    pq.write_table(
        table,
        folder / "arrow.parquet",
        use_dictionary=False,
        column_encoding="DELTA_BINARY_PACKED",
        compression="zstd",
    )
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
        version = page.evaluate("""async()=>{
          const {AsyncChdb}=await import('./vendor/index.js');
          window.db=await AsyncChdb.create({moduleUrl:location.origin+'/vendor/st/chdb.mjs',wasmUrl:location.origin+'/vendor/st/chdb.wasm'});
          return (await db.query('SELECT version()','TSV')).text().trim();
        }""")
        print("Chromium", browser.version, "ClickHouse", version)
        for name in ["v1", "arrow", "v2"]:
            path = folder / f"{name}.parquet"
            enc = pq.ParquetFile(path).metadata.row_group(0).column(0).encodings
            local = [
                r[0]
                for r in conn.execute(
                    "SELECT v FROM read_parquet(?)", [str(path)]
                ).fetchall()
            ]
            try:
                arrow = pq.read_table(path)["v"].to_pylist()
            except OSError as error:
                arrow = str(error)
            results = page.evaluate(
                """async file=>{
              const bytes=await (await fetch(file)).arrayBuffer();
              await db.putFile('/'+file,new Uint8Array(bytes));
              const results=[];
              for(let i=0;i<5;i++){
                const r=await db.query(`SELECT count(),sum(v) FROM file('/${file}','Parquet')`,'TSV');
                results.push(r.text().trim().split('\\t').map(Number));
              }
              return results;
            }""",
                path.name,
            )
            ok = (
                local == arrow == VALUES and results == [[len(VALUES), sum(VALUES)]] * 5
            )
            failed |= not ok
            print(
                json.dumps(
                    {
                        "file": path.name,
                        "encoding": enc,
                        "duckdb": local,
                        "arrow": arrow,
                        "chdb": results,
                        "ok": ok,
                    }
                )
            )
        browser.close()
        server.shutdown()
    return int(failed)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        raise SystemExit(main(Path(tmp)))
