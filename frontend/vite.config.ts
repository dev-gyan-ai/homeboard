import { defineConfig } from "vite";

export default defineConfig({
  server: {
    host: true,
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: process.env.VITE_API_PROXY_TARGET ?? "http://api:8000",
        changeOrigin: false,
      },
    },
    watch: {
      usePolling: process.env.WATCH_POLLING === "true",
    },
  },
});
