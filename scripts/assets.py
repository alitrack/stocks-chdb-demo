"""Fetch pinned inputs or use a local mirror directory. No runtime CDN."""

import hashlib
import subprocess
import sys
import tarfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
cache = root / ".cache"
cache.mkdir(exist_ok=True)
web = root / "web"
vendor = web / "vendor"
vendor.mkdir(exist_ok=True)
mirror = Path(sys.argv[1]) if len(sys.argv) > 1 else cache


def fetch(name, url, digest):
    path = mirror / name
    if not path.exists():
        if mirror != cache:
            raise FileNotFoundError(path)
        temp = path.with_suffix(".download")
        subprocess.run(
            ["curl", "-fsSL", "--retry", "3", url, "-o", str(temp)], check=True
        )
        if checksum(temp) != digest:
            raise ValueError(f"Bad download {name}")
        temp.replace(path)
    if checksum(path) != digest:
        raise ValueError(f"Bad cached asset {name}")
    return path


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


repo = "alitrack/stocks-parquet-demo"
data = fetch(
    "stock.tar",
    f"https://github.com/{repo}/releases/download/v2-data/data-v2.tar",
    "c4b14202654df59535b755def20e7ac126b6b4d8313a79b0a282e893043646f1",
)
with tarfile.open(data) as tar:
    tar.extractall(web, filter="data")
package = fetch(
    "ch.tgz",
    "https://registry.npmjs.org/chdb-wasm/-/chdb-wasm-0.4.0.tgz",
    "c49f7af6133bf9eaaadcd6cf7edae63692789846db6f9fc48a30d7a181cf2401",
)
with tarfile.open(package) as tar:
    for name in [
        "index.js",
        "async.js",
        "platform.js",
        "bindings.js",
        "worker.js",
        "status.js",
        "st/chdb.mjs",
        "st/chdb.wasm",
        "LICENSE",
    ]:
        dest = vendor / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        src = "package/" + ("" if name == "LICENSE" else "dist/") + name
        dest.write_bytes(tar.extractfile(src).read())
assert (vendor / "st/chdb.wasm").stat().st_size == 158095894
