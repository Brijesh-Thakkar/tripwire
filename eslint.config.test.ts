import { ESLint } from "eslint";
import tseslint from "typescript-eslint";
import { expect, test } from "vitest";

// The snippets are not real files, so the rules that need type information are off here.
const eslint = new ESLint({
  overrideConfig: [
    {
      ...tseslint.configs.disableTypeChecked,
      files: ["**/*.{ts,tsx}"],
      languageOptions: { parserOptions: { project: null } },
    },
  ],
});

async function rulesBrokenBy(
  code: string,
  filePath = "web/src/Example.tsx",
): Promise<(string | null)[]> {
  const [result] = await eslint.lintText(code, { filePath });
  return (result?.messages ?? []).map((message) => message.ruleId);
}

test.each([
  ["JSX attribute", "export const A = () => <p dangerouslySetInnerHTML={{ __html: 'x' }} />;"],
  ["object key", "export const a = { dangerouslySetInnerHTML: { __html: 'x' } };"],
  ["quoted object key", "export const a = { 'dangerouslySetInnerHTML': { __html: 'x' } };"],
  ["innerHTML write", "document.body.innerHTML = 'x';"],
  ["innerHTML read", "export const a = document.body.innerHTML;"],
  ["innerHTML by string", "export const a = document.body['innerHTML'];"],
  ["innerHTML by template", "export const a = document.body[`innerHTML`];"],
  ["outerHTML write", "document.body.outerHTML = 'x';"],
])("bans raw HTML: %s", async (_name, code) => {
  expect(await rulesBrokenBy(code)).toContain("no-restricted-syntax");
});

test.each([
  ["no-eval", "eval('1');"],
  ["no-implied-eval", "setTimeout('alert(1)', 1);"],
  ["no-new-func", "export const f = new Function('return 1');"],
  ["no-unsanitized/method", "document.write(location.hash);"],
])("%s is on", async (rule, code) => {
  expect(await rulesBrokenBy(code)).toContain(rule);
  expect(await rulesBrokenBy(code, "edge/src/example.ts")).toContain(rule);
});

test("plain text rendering is allowed", async () => {
  expect(await rulesBrokenBy("export const A = ({ t }: { t: string }) => <p>{t}</p>;")).toEqual([]);
});
