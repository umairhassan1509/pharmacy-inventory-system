import { Pencil } from "lucide-react";
import { Empty, Table } from "./components/UI";

export function catalogGroups(medicines, query) {
  const groups = new Map();
  const search = query.trim().toLowerCase();
  for (const item of medicines) {
    const name = item.brand || item.name;
    const key = item.brand
      ? `brand:${item.brand.toLowerCase()}`
      : String(item.id);
    if (!groups.has(key))
      groups.set(key, { key, name, brand: item.brand, category: item.category, variants: [] });
    groups.get(key).variants.push(item);
  }
  return [...groups.values()].filter(({ variants }) =>
    variants.some((item) =>
      [item.brand, item.name, item.generic_name, item.category, item.strength, item.barcode]
        .some((value) => value?.toLowerCase().includes(search)),
    ),
  ).sort((a, b) => a.name.localeCompare(b.name));
}

export default function Catalog({ groups, query, emptyMessage, onEdit, onAdd }) {
  if (!groups.length)
    return <Empty text={emptyMessage || (query.trim() ? "No catalog entries match this search." : "Add a medicine or product to begin tracking stock.")} />;

  return groups.map(({ key, name, brand, category, variants }) => (
    <details className="catalog-family" key={key} open={Boolean(query.trim()) || !brand}>
      <summary>
        <strong>{name}</strong>
        <span>{variants.length} {variants.length === 1 ? "item" : "variants"}</span>
      </summary>
      <Table
        columns={["Product / variant", "Barcode", "Usable stock", "Minimum", "Reorder suggestion", ...(onEdit ? ["Action"] : [])]}
        rows={variants}
        render={(product) => (
          <tr key={product.id}>
            <td>
              <strong>{product.name}</strong>
              <small>{product.category} · {product.strength}{product.prescription_register ? " · Prescription register" : ""}</small>
            </td>
            <td>{product.barcode || "—"}</td>
            <td><span className={product.low_stock ? "stock-low" : ""}>{product.usable_stock} units</span></td>
            <td>{product.minimum_stock}</td>
            <td>{product.reorder_quantity} units</td>
            {onEdit && (
              <td>
                <button className="icon-button" aria-label={`Edit ${product.name}`} onClick={() => onEdit(product)}>
                  <Pencil size={17} />
                </button>
              </td>
            )}
          </tr>
        )}
      />
      {brand && onAdd && (
        <button className="text-button catalog-add" onClick={() => onAdd(brand, category)}>
          Add variant to {brand}
        </button>
      )}
    </details>
  ));
}
