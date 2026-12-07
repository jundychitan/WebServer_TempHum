import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';

// The production build is written into the backend's static folder and
// committed, so the server needs no Node.js: FastAPI serves these files.
// Dev: `npm run dev` proxies the API and WebSocket to a backend on :8000.
export default defineConfig({
  plugins: [svelte()],
  build: {
    outDir: '../backend/app/static',
    emptyOutDir: true,
    chunkSizeWarningLimit: 300,
  },
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/ws': { target: 'ws://127.0.0.1:8000', ws: true },
    },
  },
});
