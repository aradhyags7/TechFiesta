/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": path.resolve(import.meta.dirname, "src") },
  },
  server: {
    port: 5173,
    // When Shrikar publishes the API, proxy /api/v1 to it here, e.g.
    // proxy: { "/api": "http://localhost:8000" },
  },
  worker: { format: "es" },
  // Found late because their views load on demand. Without this, the dev server reloads the page on first use.
  optimizeDeps: {
    include: ["@antv/g6", "@cosmos.gl/graph", "elkjs/lib/elk.bundled.js", "d3-sankey", "pixi.js", "echarts/core", "echarts/charts", "echarts/components", "echarts/renderers"],
  },
  test: {
    environment: "jsdom",
    include: ["tests/unit/**/*.test.ts", "tests/unit/**/*.test.tsx"],
    setupFiles: ["tests/unit/setup.ts"],
  },
});
