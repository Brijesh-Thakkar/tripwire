import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    projects: [
      {
        test: {
          name: "root",
          environment: "node",
          include: ["*.test.ts"],
        },
      },
      {
        extends: "./web/vite.config.ts",
        test: {
          name: "web",
          root: "web",
          environment: "jsdom",
          include: ["src/**/*.test.{ts,tsx}"],
        },
      },
      {
        test: {
          name: "edge",
          environment: "node",
          include: ["edge/test/**/*.test.ts"],
        },
      },
    ],
  },
});
