import { PRODUCT_NAME } from "./product.ts";

export function App() {
  return (
    <main>
      <title>{PRODUCT_NAME}</title>
      <h1>{PRODUCT_NAME}</h1>
      <p>A fraud decision engine that approves, holds or blocks each payment as it happens.</p>
      <p>Every payment here is simulated. No real person, card or bank.</p>
      <p>Results: not measured yet</p>
    </main>
  );
}
