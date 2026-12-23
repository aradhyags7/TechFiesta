/// <reference types="vitest/config" />
import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";

export default defineConfig(({ command, mode }) => {
  // Every variable, VITE_ or not, from apps/web/.env.local and the shell. Only
  // VITE_ ones reach the bundle; STRATUM_API_URL and STRATUM_TEST_REVIEWER_ID
  // stay here on the dev server.
  const env = loadEnv(mode, import.meta.dirname, "");
  const reviewer = env.STRATUM_TEST_REVIEWER_ID?.trim();

  return {
    plugins: [react(), tailwindcss()],
    // The replay generation in .env.local is for the dev server only. Any build,
    // whatever the mode, gets no generation, so live replay there replays the newest
    // one the API lists instead of a number baked in from someone's local env.
    define: {
      ...(command === "build" ? { "import.meta.env.VITE_STRATUM_REPLAY_GENERATION": "undefined" } : {}),
      // `pnpm dev --mode synthetic-clusters --port 5174`: the 250-account ring fixture, one command on any shell.
      ...(mode === "synthetic-clusters" ? { "import.meta.env.VITE_FIXTURE": JSON.stringify("synthetic-clusters") } : {}),
    },
    resolve: {
      alias: { "@": path.resolve(import.meta.dirname, "src") },
    },
    server: {
      host: "localhost",
      port: 5173,
      // Live mode: the browser calls /api on its own origin, so the backend needs
      // no CORS. The backend's auth on origin/backend is test-only: the header is
      // added here when STRATUM_TEST_REVIEWER_ID is set, never by the browser.
      // Unset: no header, and the API's 401 shows in the views.
      proxy: {
        "/api": {
          target: env.STRATUM_API_URL || "http://127.0.0.1:8000",
          changeOrigin: true,
          configure: (proxy) => {
            proxy.on("proxyReq", (req) => {
              req.removeHeader("x-test-reviewer-id");
              if (reviewer) req.setHeader("x-test-reviewer-id", reviewer);
            });
          },
        },
      },
    },
    worker: { format: "es" },
    // Found late because their views load on demand. Without this, the dev server reloads the page on first use.
    optimizeDeps: {
      include: ["@antv/g6", "@cosmos.gl/graph", "elkjs/lib/elk.bundled.js", "d3-sankey", "pixi.js", "echarts/core", "echarts/charts", "echarts/components", "echarts/renderers", "three", "@react-three/fiber"],
    },
    test: {
      environment: "jsdom",
      include: ["tests/unit/**/*.test.ts", "tests/unit/**/*.test.tsx"],
      setupFiles: ["tests/unit/setup.ts"],
      // The default (one per core) timed out on a busy 8-core laptop: route tests waited
      // too long and workers failed to start. With 3, both full runs passed.
      maxWorkers: 3,
    },
  };
});
