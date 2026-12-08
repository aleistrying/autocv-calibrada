// Vite config: React + Tailwind v4, dev server on 5173 proxying the API on :8000.
// API_PROXY_TARGET points the proxy at another API (e.g. a second checkout on its own port).
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";

const api = process.env.API_PROXY_TARGET ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/v1": api,
      "/health": api,
    },
  },
});
