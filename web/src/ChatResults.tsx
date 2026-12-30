// 대화로 부른 상품과 코디를 순위가 붙은 넓은 행으로 보여 준다. 근거는 서버가 준 값만 쓰고 점수는 없다
import { Link } from "react-router";
import type {
  Chat,
  ComposedOutfit,
  Conditions,
  Product,
  ProductDetail,
} from "./api/client";
import { PinItem } from "./Compose";
import { buyable, outside, totalOf, unpriced, won } from "./LookCart";
import { Cover } from "./Outfits";
import { columns } from "./ProductDetail";
import { shelfOf } from "./labels";
import { choices } from "./Search";
import { HeartButton } from "./wish";

// 코디의 부위가 아닌 상품에는 맞출 수 없다
const notWorn = ["hat", "skincare", "haircare"];
const chip = "rounded-full border px-3 py-1 text-[13px] break-keep";
const asked = `${chip} border-neutral-900 font-bold`;
const plain = `${chip} border-neutral-200 text-neutral-600`;
const row =
  "relative grid gap-x-6 gap-y-3 border-b border-neutral-200 py-5 first:border-t";

function Rank({ rank }: { rank: number }) {
  return (
    <span className="pointer-events-none absolute top-2 left-0 z-[1] rounded-md bg-neutral-900 px-2 py-1 text-sm font-bold text-white tabular-nums">
      {rank}위
    </span>
  );
}

/** 상품이 가진 속성. 말한 조건과 같은 것을 앞에 두고 진하게 표시한다 */
function evidence(product: Product, conditions: Conditions) {
  const { category, color, fit, pattern, length, materials, moods } =
    product.attributes;
  // "립"이라고 말했으면 립, 아니면 뷰티로 보인다
  const said = conditions.categories.some((one) => one === category);
  const has: [keyof typeof choices, string[]][] = [
    ["categories", [said ? category : shelfOf(category)]],
    ["colors", color ? [color.name] : []],
    ["fits", fit ? [fit] : []],
    ["patterns", pattern ? [pattern] : []],
    ["lengths", length ? [length] : []],
    ["materials", materials ?? []],
    ["moods", moods ?? []],
  ];
  const chips = has.flatMap(([name, values]) => {
    const labels: Record<string, string> = choices[name][1];
    const wanted: string[] = conditions[name];
    return values.map((value) => ({
      label: labels[value] ?? value,
      // 종류(니트, 바지)를 말했으면 서버가 그 부위의 상품만 남긴다
      match:
        wanted.includes(value) ||
        (name === "categories" && conditions.kinds.length > 0),
    }));
  });
  const { min_price, max_price } = conditions;
  if (min_price !== null)
    chips.push({ label: `${won(min_price)} 이상`, match: true });
  if (max_price !== null)
    chips.push({ label: `${won(max_price)} 이하`, match: true });
  return chips.sort((a, b) => Number(b.match) - Number(a.match));
}

export function ProductRows({
  products,
  conditions,
  busy,
  onPick,
}: {
  products: NonNullable<Chat["products"]>["items"];
  conditions: Conditions;
  busy: boolean;
  onPick: (id: string) => void;
}) {
  return (
    <ol aria-label="찾은 상품">
      {products.map((product, i) => {
        const { id, name, brand, price, list_price, stock } = product;
        const clicked = { from: "chat", position: i + 1 };
        return (
          <li
            key={id}
            className={`${row} grid-cols-[7rem_minmax(0,1fr)] md:grid-cols-[11rem_minmax(0,1fr)_11rem]`}
          >
            <Rank rank={i + 1} />
            <Link
              to={`/products/${id}`}
              state={clicked}
              tabIndex={-1}
              aria-hidden="true"
              className="row-span-2 block aspect-[5/6] self-start overflow-hidden bg-[#e6e9ee] md:row-span-1"
            >
              {product.image_url && (
                <img
                  src={product.image_url}
                  alt=""
                  loading="lazy"
                  className="size-full object-cover"
                />
              )}
            </Link>
            <div className="flex min-w-0 flex-col items-start gap-2 md:self-center">
              {brand && <p className="text-[13px] font-bold">{brand}</p>}
              <h2 className="text-base break-keep [overflow-wrap:anywhere] md:text-lg">
                <Link to={`/products/${id}`} state={clicked}>
                  {name}
                </Link>
              </h2>
              <ul aria-label="추천 근거" className="flex flex-wrap gap-1.5">
                {evidence(product, conditions).map(({ label, match }) => (
                  <li key={label} className={match ? asked : plain}>
                    {label}
                    {match && <span className="sr-only"> (말한 조건)</span>}
                  </li>
                ))}
              </ul>
              {!notWorn.includes(product.attributes.category) && (
                <button
                  type="button"
                  aria-label={`${name} 이 상품으로 코디`}
                  className="h-11 rounded-lg border border-neutral-300 px-4 text-sm font-semibold disabled:text-neutral-400"
                  disabled={busy}
                  onClick={() => onPick(id)}
                >
                  이 상품으로 코디
                </button>
              )}
            </div>
            <div className="col-start-2 flex items-start justify-between gap-2 md:col-start-3 md:flex-col md:items-end md:justify-center">
              <div className="flex flex-col gap-1 md:items-end">
                <p className="text-[13px] text-neutral-500">상품 속성 기준</p>
                <p className="text-lg font-bold tabular-nums">{won(price)}</p>
                {list_price !== null &&
                  price !== null &&
                  list_price > price && (
                    <s className="text-xs text-neutral-500">
                      {won(list_price)}
                    </s>
                  )}
                {price !== null && stock === 0 && (
                  <p className="text-xs font-semibold text-neutral-600">
                    {outside(product) ? "판매처에서 구매" : "품절"}
                  </p>
                )}
              </div>
              <HeartButton id={id} name={name} className="size-11 flex-none" />
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export function LookRows({
  looks,
  pinned,
  busy,
  onKeep,
}: {
  looks: ComposedOutfit[];
  pinned: string[];
  busy: boolean;
  onKeep: (id: string) => void;
}) {
  return (
    <ol aria-label="부른 코디">
      {looks.map((look, i) => (
        <li
          key={look.items.map((item) => item.id).join()}
          aria-label={`${i + 1}위 코디`}
          className={`${row} md:grid-cols-[11rem_minmax(0,1fr)_11rem]`}
        >
          <Rank rank={i + 1} />
          <div className="w-40 self-start md:w-full">
            <Cover outfit={look} />
          </div>
          <ul className="flex min-w-0 flex-col gap-4">
            {look.items.map((product) => (
              <PinItem
                key={product.id}
                product={product}
                on={pinned.includes(product.id)}
                disabled={busy}
                onKeep={() => onKeep(product.id)}
              >
                {product.trend && (
                  <p className={plain}>요즘 유행: {product.trend}</p>
                )}
              </PinItem>
            ))}
          </ul>
          <div className="flex flex-col gap-1 md:items-end md:self-center">
            <p className="text-[13px] break-keep text-neutral-500">
              색 조화·취향·인기 기준
            </p>
            <p className="text-lg tabular-nums">
              총액 <strong>{totalOf(look.items, look.total)}</strong>
            </p>
            <p className="text-xs text-neutral-600 tabular-nums">
              {unpriced(look.items).replace(" · ", "")}
              {look.available_total < look.total &&
                ` ${buyable(look.items, look.available_total)}`}
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
}

/** 말로 물은 상품 하나. 등록된 값만 보이고 없는 값은 없다고 적는다 */
export function DetailCard({
  product,
  onClose,
}: {
  product: ProductDetail;
  onClose: () => void;
}) {
  const { id, name, brand, price, sizes, description, attributes } = product;
  const named = (key: keyof typeof choices, values: string[]) => {
    const labels: Record<string, string> = choices[key][1];
    return values.map((value) => labels[value] ?? value).join(", ");
  };
  const facts: [string, string][] = [
    ["색", named("colors", attributes.color ? [attributes.color.name] : [])],
    ["소재", named("materials", attributes.materials ?? [])],
    ["핏", named("fits", attributes.fit ? [attributes.fit] : [])],
    ["무늬", named("patterns", attributes.pattern ? [attributes.pattern] : [])],
    ["기장", named("lengths", attributes.length ? [attributes.length] : [])],
  ];
  return (
    <section
      aria-label="상품 자세히"
      className="grid gap-4 rounded-2xl border border-neutral-900 p-4 md:grid-cols-[11rem_minmax(0,1fr)]"
    >
      {product.image_url && (
        <img
          src={product.image_url}
          alt=""
          className="aspect-[5/6] w-40 bg-[#e6e9ee] object-cover md:w-full"
        />
      )}
      <div className="flex min-w-0 flex-col items-start gap-3">
        <div className="flex w-full items-start justify-between gap-3">
          <div className="min-w-0">
            {brand && <p className="text-[13px] font-bold">{brand}</p>}
            <h2 className="text-lg break-keep [overflow-wrap:anywhere]">
              {name}
            </h2>
            <p className="font-bold tabular-nums">{won(price)}</p>
          </div>
          <button
            type="button"
            aria-label="자세히 닫기"
            className="grid size-11 flex-none place-items-center text-xl"
            onClick={onClose}
          >
            <span aria-hidden="true">×</span>
          </button>
        </div>
        <dl className="grid grid-cols-[4rem_1fr] gap-y-1 text-sm">
          {facts.map(([label, value]) => (
            <div key={label} className="contents">
              <dt className="text-neutral-600">{label}</dt>
              <dd>{value || "정보 없음"}</dd>
            </div>
          ))}
        </dl>
        {sizes.length > 0 && (
          <ul aria-label="사이즈" className="flex flex-col gap-1 text-sm">
            {sizes.map(({ size, stock, measurements }) => (
              <li key={size} className="tabular-nums">
                <strong>{size}</strong>{" "}
                {price === null
                  ? "가격 정보가 없어 살 수 없어요"
                  : stock
                    ? `재고 ${stock}개`
                    : product.stock_known
                      ? "품절"
                      : "재고는 확인하지 못했어요"}
                {measurements &&
                  columns
                    .filter(([key]) => measurements[key] != null)
                    .map(([key, label]) => ` · ${label} ${measurements[key]}cm`)
                    .join("")}
              </li>
            ))}
          </ul>
        )}
        {description && (
          <p className="line-clamp-4 text-sm whitespace-pre-line text-neutral-600">
            {description}
          </p>
        )}
        <Link
          to={`/products/${id}`}
          state={{ from: "chat" }}
          className="inline-flex min-h-11 items-center font-bold underline"
        >
          상품 화면에서 보기
        </Link>
      </div>
    </section>
  );
}
