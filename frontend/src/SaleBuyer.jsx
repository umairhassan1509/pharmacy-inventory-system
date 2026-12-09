import { Field } from "./components/UI";

export const buyerLabels = { customer: "Customer", shopkeeper: "Shopkeeper" };

export function priceForBuyer(quote, buyer) {
  return { ...quote.pricing, discount_bps: quote.buyer_discounts[buyer] };
}

export default function SaleBuyer({ buyer, onChange, disabled }) {
  return (
    <Field label="Sell to">
      <select name="buyer_type" value={buyer} onChange={(event) => onChange(event.target.value)} disabled={disabled}>
        <option value="customer">Customer · Full price</option>
        <option value="shopkeeper">Shopkeeper · 20% off</option>
      </select>
    </Field>
  );
}
