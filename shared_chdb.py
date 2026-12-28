"""Patch only the generated, pinned single-thread chDB worker for Pages."""
from hashlib import sha256
from pathlib import Path

worker = Path('web/vendor/worker.js')
wasm = worker.parent / 'st/chdb.wasm'
if sha256(wasm.read_bytes()).hexdigest() != 'fd083009c21cf350490e41d7d4d7a602fc7331048407a440f4ffbce5ccec0f23':
    raise ValueError('Unexpected local chDB fallback')
original = worker.read_bytes()
if sha256(original).hexdigest() != '652d6baf98ad5e419ef933e876f32b688545ef48e10baa716feb14d451304f7f':
    raise ValueError('Unexpected chdb-wasm worker, review before upgrading')
needle = 'const resp = await fetch(url);'
if original.count(needle.encode()) != 1:
    raise ValueError('Expected one worker fetch')
replacement = """// Modified for Pages: verify both shared chDB and the packaged fallback.
    const shared = 'https://alitrack.github.io/wasm-assets/sha256/fd083009c21cf350490e41d7d4d7a602fc7331048407a440f4ffbce5ccec0f23/chdb.wasm';
    const integrity = 'sha256-/QgwCcIc81BJDkHX1NemAvxzMQSEB6RA9P+85czsDyM=';
    async function verified(path) {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 120000);
        try {
            const r = await fetch(path, {integrity, redirect:'error', credentials:'omit', signal:controller.signal});
            if (r.status !== 200 || r.headers.get('content-type')?.split(';')[0] !== 'application/wasm') {
                throw Error('Unexpected chDB response ' + r.status);
            }
            return r;
        } finally { clearTimeout(timer); }
    }
    let resp;
    if (self.location.origin === 'https://alitrack.github.io') {
        try { resp = await verified(shared); }
        catch (error) { console.warn('Shared chDB unavailable, using bundled copy', error); }
    }
    if (!resp) resp = await verified(url);"""
worker.write_bytes(original.replace(needle.encode(), replacement.encode()))
