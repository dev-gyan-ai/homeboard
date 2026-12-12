import { Agent } from "node:http";
import path from "node:path";
import { tanstackRouter } from "@tanstack/router-plugin/vite";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig(({ mode }) => ({
  plugins: [
    tanstackRouter({
      target: "react",
      // Route components are lazy chunks in the app. Under Vitest (mode "test") they are
      // imported eagerly, so the module graph is ready before a test starts: otherwise the first
      // render in each test file waits for the chunk to be transformed, which can exceed
      // testing-library's 1 s findBy/waitFor timeout when the machine is busy.
      autoCodeSplitting: mode !== "test",
    }),
    react(),
    tailwindcss(),
  ],
  resolve: {
    alias: { "@": path.resolve(import.meta.dirname, "src") },
  },
  server: {
    host: true,
    port: 5173,
    strictPort: true,
    allowedHosts: ["localhost", "web-e2e"],
    proxy: {
      "/api": {
        target: process.env.VITE_API_PROXY_TARGET ?? "http://api:8000",
        changeOrigin: false,
        // Reuse connections to the API. Without an agent every proxied request opens a new
        // socket and resolves "api" with getaddrinfo on libuv's 4-thread pool, which the
        // polling file watcher (WATCH_POLLING, Windows bind mounts) keeps busy: each /api call
        // then waited about 300 ms and parallel calls queued behind each other.
        // `timeout` drops idle sockets after 4 s, before uvicorn closes them at its 5 s
        // keep-alive limit: reusing a socket the server is closing fails with ECONNRESET,
        // which Vite would return as a 500 (S1-011 review A8).
        agent: new Agent({ keepAlive: true, timeout: 4_000 }),
      },
    },
    watch: {
      usePolling: process.env.WATCH_POLLING === "true",
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    // Multi-step user-event tests take about 3.3 s when several Docker stacks share the CPU,
    // close to Vitest's 5 s default. testing-library's 1 s findBy/waitFor timeout is unchanged.
    testTimeout: 15_000,
    include: ["src/**/*.test.{ts,tsx}", "scripts/**/*.test.ts"],
  },
}));
