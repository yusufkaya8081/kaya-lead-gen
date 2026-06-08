import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'path'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: '/static/app/',
  build: {
    outDir: path.resolve(__dirname, '../static/app'),
    emptyOutDir: true,
  },
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:5000',
        changeOrigin: true,
      },
      '/stream': {
        target: 'http://127.0.0.1:5000',
        changeOrigin: true,
      },
      '/export': {
        target: 'http://127.0.0.1:5000',
        changeOrigin: true,
      },
    },
  },
})
