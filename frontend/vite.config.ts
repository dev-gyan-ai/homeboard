import { lookup as dnsLookup, type LookupAddress } from "node:dns";
import { Agent } from "node:http";
import type { LookupFunction } from "node:net";
import path from "node:path";
import { tanstackRouter } from "@tanstack/router-plugin/vite";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// DNS answers for the /api proxy, kept for 10 s and shared by concurrent lookups (S2-015).
// dns.lookup runs on libuv's 4-thread pool, which the polling file watcher (WATCH_POLLING,
// Windows bind mounts) keeps full of fs.stat calls: each lookup for a new proxy socket waited
// about 600 ms in that queue, so the 5 parallel calls of the Home page finished at 0.6, 1.2,
// 1.9, 2.6 and 3.2 s. A cache hit skips the pool; an answer older than the TTL is still used
// while a fresh lookup runs in the background (so a changed container IP is picked up).
const DNS_TTL_MS = 10_000;
type DnsEntry = { at: number; answer: Promise<LookupAddress[]>; last?: LookupAddress[] };
const dnsCache = new Map<string, DnsEntry>();

function resolveInto(hostname: string, previous?: LookupAddress[]): DnsEntry {
  const entry: DnsEntry = {
    at: Date.now(),
    last: previous,
    answer: new Promise<LookupAddress[]>((resolve, reject) => {
      dnsLookup(hostname, { all: true }, (error, addresses) => {
        if (error) {
          reject(error);
        } else {
          resolve(addresses);
        }
      });
    }),
  };
  entry.answer.then(
    (addresses) => {
      entry.last = addresses;
    },
    () => {
      // never cache a failure: keep the previous answer, or forget the host (unless a newer
      // lookup has replaced this one meanwhile)
      if (dnsCache.get(hostname) !== entry) return;
      if (previous)
        dnsCache.set(hostname, { at: 0, answer: Promise.resolve(previous), last: previous });
      else dnsCache.delete(hostname);
    },
  );
  dnsCache.set(hostname, entry);
  return entry;
}

const cachedLookup: LookupFunction = (hostname, options, callback) => {
  let hit = dnsCache.get(hostname);
  if (!hit || Date.now() - hit.at > DNS_TTL_MS) hit = resolveInto(hostname, hit?.last);
  // the newest known answer, else wait for the first lookup
  const ready = hit.last ? Promise.resolve(hit.last) : hit.answer;
  ready.then(
    (addresses) => {
      const family = options.family === "IPv4" ? 4 : options.family === "IPv6" ? 6 : options.family;
      const wanted = family === 4 || family === 6 ? family : 0;
      const usable = addresses.filter((a) => wanted === 0 || a.family === wanted);
      const first = usable[0];
      if (!first)
        callback(Object.assign(new Error(`no address for ${hostname}`), { code: "ENOTFOUND" }), "");
      else if (options.all) callback(null, usable);
      else callback(null, first.address, first.family);
    },
    (error: unknown) => {
      callback(error as NodeJS.ErrnoException, "");
    },
  );
};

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
        agent: new Agent({ keepAlive: true, timeout: 4_000, lookup: cachedLookup }),
      },
    },
    // Compile the app's modules in the background as soon as the dev server starts, instead of
    // on a page's first visit: the first visit to the estimate editor waited about 12 s, and the
    // catalog, leads and estimates pages about 5 s, for Babel to compile their modules one
    // import level at a time (S2-015).
    warmup: {
      clientFiles: [
        "./src/main.tsx",
        "./src/routes/**/*.tsx",
        "./src/features/**/*.tsx",
        "!**/*.test.tsx",
      ],
    },
    watch: {
      usePolling: process.env.WATCH_POLLING === "true",
      // Polling stats every watched file (about 530) on each tick, on libuv's 4-thread pool.
      // At chokidar's default 100 ms that filled the pool on Windows bind mounts, so serving
      // modules and proxy DNS lookups queued behind it: a cold Home page load took about 20 s
      // (1 s with polling off). One second keeps the pool mostly free; HMR picks up an edit
      // within a second (S2-015).
      interval: 1_000,
      binaryInterval: 2_000,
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
