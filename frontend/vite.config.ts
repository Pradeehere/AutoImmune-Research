import { dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
// @ts-expect-error plain JavaScript, shared with the tests
import { evidencePlugin } from './build/split-snapshot.mjs';

const root = dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  plugins: [react(), evidencePlugin({ root })],
  build: {
    rollupOptions: { output: { manualChunks: { react: ['react', 'react-dom', 'react-dom/client'] } } },
  },
  server: {
    port: 5173,
    host: '127.0.0.1',
    proxy: { '/v1': 'http://127.0.0.1:8000' },
  },
});
