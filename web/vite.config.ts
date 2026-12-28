import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // 화면과 서버를 같은 주소로 쓴다. 배포에서도 /api는 서버로 간다
    proxy: { "/api": process.env.API_URL ?? "http://localhost:8000" },
  },
  // e2e/는 Playwright가 돌린다(npm run e2e)
  test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"] },
});
