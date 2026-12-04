import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    headers: { 'Referrer-Policy': 'no-referrer' },
    // In development, the browser talks only to Vite (port 5173). Anything starting with /api
    // is forwarded to the Python API, so the browser sees one site and needs no CORS setup.
    proxy: { '/api': 'http://localhost:8000' },
  },
  test: {
    environment: 'jsdom', // a fake browser inside Node, so components can be drawn in tests
    setupFiles: ['./src/test/setup.ts'],
    restoreMocks: true,
  },
})
