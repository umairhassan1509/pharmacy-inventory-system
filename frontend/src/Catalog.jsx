import { useState } from "react";
import { Pencil } from "lucide-react";
import { Empty, Table } from "./components/UI";

export function catalogGroups(medicines, query) {
  const groups = new Map();
  const search = query.trim().toLowerCase();
  for (const item of medicines) {
    const { brand, family, category } = item;
    const name = family && brand && !family.toLowerCase().startsWith(brand.toLowerCase() + " ")
      && family.toLowerCase() !== brand.toLowerCase() ? `${brand} ${family}` : family || brand || item.name;
    const key = JSON.stringify(item.family_key);
    if (!groups.has(key))
      groups.set(key, { key, name, brand, family, category, variants: [] });
    groups.get(key).variants.push(item);
  }
  return [...groups.values()].filter(({ name, variants }) =>
    name.toLowerCase().includes(search) || variants.some((item) =>
      [item.brand, item.family, item.name, item.generic_name, item.category, item.strength, item.barcode]
        .some((value) => value?.toLowerCase().includes(search)),
    ),
  ).sort((a, b) => a.name.localeCompare(b.name));
}

const PAGE_SIZE = 25;

export default function Catalog({ groups, query, emptyMessage, onEdit, onAdd }) {
  const [requestedPage, setPage] = useState(1);
  const pages = Math.ceil(groups.length / PAGE_SIZE);
  const page = Math.min(requestedPage, pages);
  const first = (page - 1) * PAGE_SIZE;
  if (!groups.length)
    return <Empty text={emptyMessage || (query.trim() ? "No catalog entries match this search." : "Add a medicine or product to begin tracking stock.")} />;

  return <>
    {groups.slice(first, first + PAGE_SIZE).map(({ key, name, brand, family, category, variants }) => (
    <details className="catalog-family" key={key} open={Boolean(query.trim()) || variants.length === 1}>
      <summary>
        <strong>{name}</strong>
        <span>{variants.length} {variants.length === 1 ? "variant" : "variants"} · {variants.reduce((total, product) => total + product.usable_stock, 0).toLocaleString()} units</span>
      </summary>
      <Table
        columns={["Variant", "Pack / strength", "Barcode", "Usable stock", "Sale Price 1 · PKR", "Sale Price 2 · PKR", ...(onEdit ? ["Action"] : [])]}
        rows={variants}
        render={(product) => (
          <tr key={product.id}>
            <td>
              <strong>{product.name}</strong>
              <small>{product.category}{product.prescription_register ? " · Prescription register" : ""}</small>
            </td>
            <td>{product.strength}</td>
            <td>{product.barcode || "—"}</td>
            <td>
              <span className={product.low_stock ? "stock-low" : ""}>{product.usable_stock} units</span>
              <small>Min. {product.minimum_stock}{product.low_stock ? ` · Order +${product.reorder_quantity}` : ""}</small>
            </td>
            <td>{product.unit_price ?? "—"}</td>
            <td>{product.wholesale_price ?? "—"}</td>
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
      {(brand || family) && onAdd && (
        <button className="text-button catalog-add" onClick={() => onAdd(brand, family, category)}>
          Add variant to {name}
        </button>
      )}
    </details>
    ))}
    {pages > 1 && <div className="pagination">
      <button className="button outline" type="button" disabled={page <= 1}
        onClick={() => setPage(page - 1)}>Previous</button>
      <span>Page {page} of {pages}</span>
      <button className="button outline" type="button" disabled={page >= pages}
        onClick={() => setPage(page + 1)}>Next</button>
    </div>}
  </>;
}
