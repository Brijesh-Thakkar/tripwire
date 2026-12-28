import js from "@eslint/js";
import { defineConfig, globalIgnores } from "eslint/config";
// @ts-expect-error -- this plugin ships no type definitions
import noUnsanitized from "eslint-plugin-no-unsanitized";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

const RAW_HTML = "/^(dangerouslySetInnerHTML|innerHTML|outerHTML)$/";
const RAW_HTML_MESSAGE = "Raw HTML is banned (SEC-18). Render user text as text.";

export default defineConfig(
  globalIgnores([
    "**/dist/",
    "**/.wrangler/",
    "**/.cache/",
    "**/.tools/",
    "**/.venv/",
    "**/.claude/",
    "edge/worker-configuration.d.ts",
  ]),
  { linterOptions: { reportUnusedDisableDirectives: "error" } },
  js.configs.recommended,
  {
    files: ["**/*.{ts,tsx}"],
    extends: [tseslint.configs.strictTypeChecked],
    languageOptions: {
      parserOptions: {
        project: [
          "tsconfig.json",
          "web/tsconfig.json",
          "edge/tsconfig.json",
          "edge/tsconfig.test.json",
        ],
        tsconfigRootDir: import.meta.dirname,
      },
    },
  },
  {
    files: ["web/src/**/*.{ts,tsx}"],
    extends: [reactHooks.configs.flat.recommended],
    languageOptions: { globals: globals.browser }, // no-implied-eval only checks known globals
  },
  {
    files: ["edge/src/**/*.ts"],
    languageOptions: { globals: globals.serviceworker },
  },
  {
    files: ["**/*.mjs"],
    languageOptions: { globals: globals.node },
  },
  {
    files: ["tests/load/*.js"], // k6 runs these, not Node.js
    languageOptions: { globals: { __ENV: "readonly", console: "readonly", open: "readonly" } },
  },
  {
    // SEC-18: no raw HTML and no code from strings, in any file.
    extends: [noUnsanitized.configs.recommended],
    rules: {
      "no-eval": "error",
      "no-implied-eval": "error",
      "no-new-func": "error",
      "no-restricted-syntax": [
        "error",
        // Every way to name them: JSX attribute, object key, el.x, el["x"], el[`x`].
        ...[
          `JSXIdentifier[name=${RAW_HTML}]`,
          `Identifier[name=${RAW_HTML}]`,
          `Literal[value=${RAW_HTML}]`,
          `TemplateElement[value.cooked=${RAW_HTML}]`,
        ].map((selector) => ({ selector, message: RAW_HTML_MESSAGE })),
      ],
    },
  },
);
