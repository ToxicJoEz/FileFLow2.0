import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  base: './',
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: process.env.FILEFLOW_API_URL ? new URL(process.env.FILEFLOW_API_URL).origin : 'https://fileflow20-production.up.railway.app',
        changeOrigin: true,
        secure: true,
        headers: {
          'Origin': ''
        }
      }
    }
  }
})
