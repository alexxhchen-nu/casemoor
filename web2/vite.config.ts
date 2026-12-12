import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Dev server proxies /api to the backend (port 8000), same as web/.
// Fonts and scripts are bundled locally; never reference remote ones
// (DESIGN.md section 3, ADR 0011 CSP).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
