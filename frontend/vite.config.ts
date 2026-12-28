import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development the page runs on Vite (npm run dev) and talks to `adl-monitor` on :8000.
// In production FastAPI serves the built files and the API from one origin.
const server = process.env.ADL_MONITOR_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // #372: the Help page bundles ../docs/guide (lib/guideFiles.ts); the dev server may read it
    fs: { allow: [".", "../docs/guide"] },
    proxy: {
      "/api": server,
      "/ws": { target: server.replace(/^http/, "ws"), ws: true },
    },
  },
  build: { chunkSizeWarningLimit: 1000 },
  test: { include: ["src/**/*.test.ts"], environment: "node" },
});
