"""Run the same generated files through two native clients, DuckDB and two workers."""

import argparse
import functools
import hashlib
import json
import shutil
import subprocess
import sys
from http.server import ThreadingHTTPServer
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import chdb
import duckdb
from interop import CASES, FIX, OLD
from parquet_roundtrip import Quiet, prepare_vendor
from playwright.sync_api import sync_playwright

ASSETS = {
    "vendor/apache-arrow.esm.js": "815fe529fcfd839de06b7884e8dbfb705f1d988e4e5b472460412452537f5ffd",
    "vendor/duckdb-browser-eh.worker.js": "f8ab72b6b90b3ad83077d47426d4a99d5d9a4c7e07cba1a2be37d655adc7c1ab",
    "vendor/duckdb-wasm.esm.js": "92ec6eef899568389162b8edf89c1f624bda65cf44f2c3ccd04e73e0cf8a528a",
    "vendor/flatbuffers.esm.js": "e2e255fa750cc1ba9c2dbae40290cc8cb00a39546c926f86a49164ad1dea308f",
    "vendor/tslib.esm.js": "4f4982b6423bc56309d1d97cc76b26a4dc0e36c6cec7fee540a2ff8e0f408115",
    "vendor/duckdb-eh.wasm": "4c221bfa59c11f24dbd750e70c90b9252eca6eec5633936e6a2ec766e55fd879",
    "extensions/v1.4.3/wasm_eh/parquet.duckdb_extension.wasm": "22765c8f7dc741cda2b571a66ac7bb355295d7d69a6c37e5315b265672984f55",
}


def setup(page):
    return page.evaluate("""async()=>{
 const {AsyncChdb}=await import('./vendor/index.js');
 window.ch=await AsyncChdb.create({moduleUrl:location.origin+'/vendor/st/chdb.mjs',wasmUrl:location.origin+'/vendor/st/chdb.wasm'});
 const d=await import('./vendor/duckdb-wasm.esm.js');
 window.db=new d.AsyncDuckDB(new d.ConsoleLogger(),new Worker('./vendor/duckdb-browser-eh.worker.js'));
 await db.instantiate(location.origin+'/vendor/duckdb-eh.wasm');
 await db.open({allowUnsignedExtensions:true});window.c=await db.connect();
 await c.query(`SET custom_extension_repository='${location.origin}/extensions'`);
 await c.query('FORCE INSTALL parquet');await c.query('LOAD parquet');
 return {'duck-wasm':(await c.query('select version() as v')).get(0).v,'ch-wasm':(await ch.query('SELECT version()','TSV')).text().trim()};
 }""")


def browser_read(page, name, digest):
    return page.evaluate(
        r"""async ([name,expected])=>{
 const bytes=new Uint8Array(await (await fetch(name)).arrayBuffer());
 const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
 if(hash!==expected)throw Error(name);
 await db.registerFileBuffer(name,bytes.slice());await ch.putFile('/'+name,bytes.slice());
 const out={'duck-wasm':[],'ch-wasm':[]};
 for(let i=0;i<3;i++){
 try{out['duck-wasm'].push((await c.query(`select v from read_parquet('${name}')`)).toArray().map(r=>r.v))}catch(e){out['duck-wasm'].push({error:String(e)})}
 try{const q=await ch.query(`SELECT v FROM file('/${name}','Parquet') SETTINGS max_threads=1`,'TSV');out['ch-wasm'].push(q.text().trimEnd().split('\n').map(x=>/^\d+$/.test(x)?Number(x):x))}catch(e){out['ch-wasm'].push({error:String(e)})}
 }return out;
 }""",
        [name, digest],
    )


def local(binary, folder, sql, fmt="TSV"):
    p = subprocess.run(
        [binary, "local", "--query", sql, "--format", fmt],
        cwd=folder,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if p.returncode:
        raise RuntimeError((p.returncode, p.stderr))
    return p.stdout


def rows(text):
    return [int(v) for v in text.splitlines()]


def run(args, folder):
    prepare_vendor(folder)
    for name, digest in ASSETS.items():
        data = (args.web / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(name)
        path = folder / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
    for writer in (OLD, FIX):
        subprocess.run(
            [
                "uv",
                "run",
                "--no-project",
                "--python",
                "3.14",
                "--with",
                "duckdb==" + writer,
                "--with",
                "pyarrow==26.0.1",
                "python",
                str(Path(__file__).with_name("interop.py")),
                "write",
                str(folder),
                writer,
            ],
            check=True,
        )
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
        versions = setup(page) | {
            "clickhouse-local": click("SELECT version()").strip(),
            "chdb-native": str(chdb.query("SELECT version()", "TSV")).strip(),
            "duck-native": con.execute("select version()").fetchall()[0][0],
            "chromium": browser.version,
            "chdb": version("chdb"),
            "chdb-core": version("chdb-core"),
        }
        print(json.dumps({"versions": versions}), flush=True)
        for group in [OLD + "-v1", FIX + "-v1", "arrow", FIX + "-v2", OLD + "-v2"]:
            for i, values in enumerate(CASES):
                path = folder / f"{group}-{i}.parquet"
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                out = browser_read(page, path.name, digest)
                sql = f"SELECT v FROM file('{path.name}','Parquet') SETTINGS max_threads=1"
                native_sql = sql.replace(path.name, str(path).replace("'", "''"))
                for key in ["duck-native", "chdb-native", "clickhouse-local"]:
                    out[key] = []
                    for _ in range(3):
                        try:
                            if key == "duck-native":
                                result = [
                                    r[0]
                                    for r in con.execute(
                                        "select v from read_parquet(?)", [str(path)]
                                    ).fetchall()
                                ]
                            elif key == "chdb-native":
                                result = rows(str(chdb.query(native_sql, "TSV")))
                            else:
                                result = rows(click(sql))
                        except Exception as e:  # noqa: BLE001 - preserve errors and fail the run
                            result = {"error": str(e).replace(str(folder), "<tmp>")}
                        out[key].append(result)
                if set(out) != {
                    "duck-native",
                    "chdb-native",
                    "clickhouse-local",
                    "duck-wasm",
                    "ch-wasm",
                } or any(x != [list(values)] * 3 for x in out.values()):
                    failed = True
                print(
                    json.dumps(
                        {
                            "group": group,
                            "case": i,
                            "sha256": digest,
                            "expected": values,
                            "results": out,
                        }
                    ),
                    flush=True,
                )
        browser.close()
        server.shutdown()
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("web", type=Path)
    parser.add_argument("clickhouse", type=Path)
    with TemporaryDirectory() as tmp:
        sys.exit(run(parser.parse_args(), Path(tmp)))
