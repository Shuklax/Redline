import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    environment: "node",
    include: ["lib/**/*.test.ts", "tests/**/*.test.ts"],
    coverage: {
      provider: "v8",
      reporter: ["text", "lcov"],
      reportsDirectory: "coverage",
      // Only the pure display helpers are unit-tested; api.ts/hooks.ts/session.tsx
      // are browser + network wiring exercised by the app, not by unit tests.
      include: ["lib/format.ts"],
      exclude: ["lib/**/*.test.ts"],
    },
  },
});
