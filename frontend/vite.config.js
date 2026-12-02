import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 本地页面走查：npm run dev 后，/api 代理到后端（默认 127.0.0.1:12600，
// 可用 VITE_API_TARGET 覆盖）。容器内仍由 nginx.conf 代理到 api:12600。
const apiTarget = process.env.VITE_API_TARGET || "http://127.0.0.1:12600";

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    proxy: {
      "/api": {
        target: apiTarget,
        changeOrigin: true,
      },
    },
  },
});
