import { cleanup, render, screen } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, beforeEach, expect, test } from "vitest";

import indexHtml from "../index.html?raw";
import { App } from "./App.tsx";
import { PRODUCT_NAME } from "./product.ts";

beforeEach(() => {
  // Use the real page's language, so axe checks what visitors get.
  const page = new DOMParser().parseFromString(indexHtml, "text/html");
  document.documentElement.lang = page.documentElement.lang;
  render(<App />);
});

afterEach(cleanup);

test("says what it is, that payments are simulated and that nothing is measured", () => {
  expect(screen.getByText(/^A fraud decision engine/)).toBeDefined();
  expect(
    screen.getByText("Every payment here is simulated. No real person, card or bank."),
  ).toBeDefined();
  expect(screen.getByText("Results: not measured yet")).toBeDefined();
});

test("has one h1 and a title, both the product name", () => {
  const headings = screen.getAllByRole("heading", { level: 1 });
  expect(headings.map((heading) => heading.textContent)).toEqual([PRODUCT_NAME]);
  expect(document.title).toBe(PRODUCT_NAME);
});

test("axe finds no accessibility violations", async () => {
  // jsdom draws nothing, so axe cannot measure colour contrast here.
  const results = await axe.run(document, { rules: { "color-contrast": { enabled: false } } });
  expect(results.passes.length).toBeGreaterThan(0);
  expect(results.violations).toEqual([]);
});
