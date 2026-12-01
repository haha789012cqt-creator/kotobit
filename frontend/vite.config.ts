import { gzipSync } from 'node:zlib';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [
    react(), tailwindcss(),
    {
      name: 'precompress-text-assets',
      apply: 'build',
      generateBundle(_, bundle) {
        for (const [name, asset] of Object.entries(bundle)) {
          if (!/\.(js|css)$/.test(name)) continue;
          const bytes = Buffer.from(asset.type === 'chunk' ? asset.code : asset.source);
          if (bytes.length >= 1024) this.emitFile({ type: 'asset', fileName: name + '.gz', source: gzipSync(bytes) });
        }
      },
    },
  ],
  server: { proxy: { '/api': 'http://127.0.0.1:8000', '/media': 'http://127.0.0.1:8000' } },
});
