import { defineConfig } from 'vite'

export default defineConfig({
  server: {
    port: 5173,
    proxy: {
      // Proxy media to backend to avoid cross-origin issues in dev
      '/media': 'http://127.0.0.1:8000',
      '/thumbnail': 'http://127.0.0.1:8000',
    },
  },
})