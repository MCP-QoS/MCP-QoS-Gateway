import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Built into the Python package so `pip install mcp-qos` ships the console.
// In development (`npm run dev`) API calls go to a running gateway (default :8010).
const GATEWAY = process.env.MCPQOS_GATEWAY ?? 'http://127.0.0.1:8010'

export default defineConfig({
  base: '/ui/',
  plugins: [react()],
  build: {
    outDir: '../mcpqos/ui/static',
    emptyOutDir: true,
    chunkSizeWarningLimit: 600,
    // Stable names: the gateway serves these with no-cache, and a rebuild only changes content.
    rollupOptions: { output: { entryFileNames: 'assets/console.js', chunkFileNames: 'assets/[name].js', assetFileNames: 'assets/console[extname]' } },
  },
  server: {
    port: 5177,
    strictPort: true,
    proxy: {
      '/control': { target: GATEWAY, changeOrigin: true },
      '/trust': { target: GATEWAY, changeOrigin: true },
      '/healthz': { target: GATEWAY, changeOrigin: true },
    },
  },
})
