import { readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { gzipSync } from 'node:zlib';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [
    react(), tailwindcss(),
    {
      name: 'precompress-assets',
      apply: 'build',
      async writeBundle(options, bundle) {
        if (!options.dir) return;
        const output = options.dir;
        await Promise.all(Object.keys(bundle).filter(name => /\.(js|css|ttf|wasm)$/.test(name)).map(async name => {
          const file = resolve(output, name);
          const bytes = await readFile(file);
          if (bytes.length >= 1024) await writeFile(file + '.gz', gzipSync(bytes));
        }));
      },
    },
  ],
  server: { proxy: { '/api': 'http://127.0.0.1:8000', '/media': 'http://127.0.0.1:8000' } },
});
