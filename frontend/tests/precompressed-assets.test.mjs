import assert from 'node:assert/strict';
import {existsSync, readdirSync, readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import test from 'node:test';

const assets = new URL('../dist/assets/', import.meta.url);
test('each gzip sidecar decodes to the final Vite output including lazy import mappings',
  {skip: !existsSync(assets) && 'Build the frontend first'}, () => {
    const names = readdirSync(assets).filter(name => /\.(js|css)$/.test(name));
    assert.ok(names.length);
    for (const name of names) {
      const raw = readFileSync(new URL(name, assets));
      if (raw.length >= 1024)
        assert.ok(raw.equals(gunzipSync(readFileSync(new URL(name + '.gz', assets)))), name);
    }
  });
