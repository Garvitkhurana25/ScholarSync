import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  test: {
    environment: 'jsdom',
    globals: false,
    setupFiles: ['./src/test-setup.js'],
    css: false,
  },
  plugins: [
    react(),
    tailwindcss(),
  ],
  server: {
    proxy: {
      // Forward API calls to Django so the SPA shares an origin with the
      // backend (session cookies + CSRF work cleanly in development).
      // Override with VITE_API_PROXY to point the dev server at another backend.
      '/api': process.env.VITE_API_PROXY || 'http://127.0.0.1:8000',
    },
  },
})
