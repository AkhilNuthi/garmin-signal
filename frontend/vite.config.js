import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => ({
  // Static demo: relative paths work under /garmin_dashboard/ or a unique Pages domain (routes live in the hash).
  base: mode === 'demo' ? './' : '/',
  plugins: [react()],
  // Override with SIGNAL_API_URL when the API runs elsewhere (e.g. another port).
  server: { proxy: { '/api': process.env.SIGNAL_API_URL ?? 'http://127.0.0.1:8000' } },
  build: {
    rollupOptions: {
      output: {
        // Long-lived vendor chunks so page code changes don't invalidate library caches.
        manualChunks: { react: ['react', 'react-dom', 'react-router-dom'], query: ['@tanstack/react-query'], maplibre: ['maplibre-gl'] },
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.js'],
    env: { TZ: 'Asia/Kolkata' },
    css: { modules: { classNameStrategy: 'non-scoped' } },
  },
}))
