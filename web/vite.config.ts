import path from "path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// In dev, Vite serves the UI and proxies /api to Django (`make dev` runs both).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(import.meta.dirname, "./src"),
    },
  },
  server: {
    port: Number(process.env.KSEF_WEB_PORT ?? 4849),
    proxy: {
      "/api": {
        target: `http://localhost:${process.env.KSEF_API_PORT ?? 4848}`,
        changeOrigin: true,
      },
    },
  },
})
