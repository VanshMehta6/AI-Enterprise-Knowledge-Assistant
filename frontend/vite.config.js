import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Strict CSP is injected for production builds only (the dev server needs inline scripts for hot reload).
const csp = {
  name: 'kh-csp',
  apply: 'build',
  transformIndexHtml: (html) =>
    html.replace(
      '<head>',
      `<head>\n    <meta http-equiv="Content-Security-Policy" content="default-src 'self'; connect-src 'self' http://127.0.0.1:*; style-src 'self' 'unsafe-inline'; img-src 'self' data:" />`
    ),
}

export default defineConfig({
  base: './',
  plugins: [react(), csp],
  server: { port: 5173, host: '127.0.0.1' },
})
