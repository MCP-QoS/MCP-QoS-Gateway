import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The Lab frontend is a pure client of the FastAPI backend (lab/server.py on :8100).
// Proxy same-origin /api and /ws to it in dev so there is no CORS and the production
// build can be served from any origin behind the same reverse proxy.
const BACKEND = process.env.LAB_BACKEND ?? 'http://127.0.0.1:8100';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: BACKEND, changeOrigin: true },
      '/ws': { target: BACKEND, changeOrigin: true, ws: true },
      '/paper': { target: BACKEND, changeOrigin: true },
    },
  },
  build: { outDir: 'dist', sourcemap: true },
});
