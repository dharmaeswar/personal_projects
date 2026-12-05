import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/events': 'http://127.0.0.1:8080',
      '/health': 'http://127.0.0.1:8080',
      '/metrics': 'http://127.0.0.1:8080',
      '/clusters': 'http://127.0.0.1:8080',
      '/quarantine': 'http://127.0.0.1:8080',
      '/identities': 'http://127.0.0.1:8080',
      '/segments': 'http://127.0.0.1:8080',
    },
  },
})
