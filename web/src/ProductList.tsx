import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api, type Attributes, type Product } from "./api/client";
import {
  categoryLabels,
  colorLabels,
  fitLabels,
  kindLabels,
  lengthLabels,
  materialLabels,
  moodLabels,
  patternLabels,
} from "./labels";

async function fetchProducts() {
  const { data } = await api.GET("/api/products");
  if (!data) throw new Error("상품을 불러오지 못했어요");
  return data.items;
}

export function ProductList() {
  const products = useQuery({
    queryKey: ["products"],
    queryFn: fetchProducts,
  });

  return (
    <main className="mx-auto max-w-5xl px-4 py-8 text-neutral-900">
      <h1 className="mb-6 text-2xl font-bold">상품</h1>
      {products.isPending && <p role="status">불러오는 중이에요</p>}
      {products.isError && (
        <div role="alert">
          <p>상품을 불러오지 못했어요.</p>
          <button
            type="button"
            className="mt-2 rounded border border-neutral-400 px-3 py-1.5"
            onClick={() => products.refetch()}
          >
            다시 불러오기
          </button>
        </div>
      )}
      {products.data?.length === 0 && <p>아직 상품이 없어요.</p>}
      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {products.data?.map((product) => (
          <ProductCard key={product.id} product={product} />
        ))}
      </ul>
    </main>
  );
}

function ProductCard({ product }: { product: Product }) {
  return (
    <li className="rounded-lg border border-neutral-200 p-4">
      {product.image_url && (
        <img
          src={product.image_url}
          alt=""
          loading="lazy"
          className="mb-3 aspect-[4/5] w-full rounded object-cover"
        />
      )}
      <p className="text-xs text-neutral-600">{kindLabels[product.kind]}</p>
      {product.brand && <p className="mt-1 text-sm">{product.brand}</p>}
      <h2 className="mt-1 font-medium">
        <Link to={`/products/${product.id}`} className="underline">
          {product.name}
        </Link>
      </h2>
      <p className="mt-1 text-lg font-bold">
        {product.price.toLocaleString("ko-KR")}원
      </p>
      {product.list_price != null && product.list_price > product.price && (
        <p className="text-sm text-neutral-600">
          정가 <s>{product.list_price.toLocaleString("ko-KR")}원</s>
        </p>
      )}
      <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
        {attributeRows(product.attributes).map(([name, value]) => (
          <div key={name} className="contents">
            <dt className="text-neutral-600">{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </li>
  );
}

/** 모르거나 해당 없는 속성은 줄을 만들지 않는다 */
function attributeRows(attributes: Attributes) {
  const { category, color, fit, pattern, length, materials, moods } =
    attributes;
  const rows: [string, string | null | undefined][] = [
    ["카테고리", categoryLabels[category]],
    ["색", color && colorLabels[color.name]],
    ["핏", fit && fitLabels[fit]],
    ["패턴", pattern && patternLabels[pattern]],
    ["기장", length && lengthLabels[length]],
    ["소재", materials.map((m) => materialLabels[m]).join(", ")],
    ["분위기", moods.map((m) => moodLabels[m]).join(", ")],
  ];
  return rows.filter(([, value]) => value);
}
