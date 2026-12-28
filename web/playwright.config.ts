import { defineConfig, devices } from "@playwright/test";
import { baseURL } from "./e2e/stack";

export default defineConfig({
  testDir: "e2e",
  globalSetup: "./e2e/stack.ts",
  // 서비스와 DB 하나를 함께 쓴다
  workers: 1,
  timeout: 120_000,
  expect: { timeout: 20_000 },
  forbidOnly: !!process.env.CI,
  use: {
    ...devices["Desktop Chrome"],
    baseURL,
    // 실패하면 화면 기록을 남긴다
    trace: "retain-on-failure",
    video: "retain-on-failure",
    screenshot: "only-on-failure",
  },
});
