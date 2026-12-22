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
        test: {
          name: "edge",
          environment: "node",
          include: ["edge/test/**/*.test.ts"],
        },
      },
    ],
  },
});
