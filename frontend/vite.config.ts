import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // In development, the browser talks only to Vite (port 5173). Anything starting with /api
    // is forwarded to the Python API, so the browser sees one site and needs no CORS setup.
    proxy: { '/api': 'http://localhost:8000' },
  },
})
