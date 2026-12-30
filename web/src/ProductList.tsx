import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { api, type Clicked, type ListQuery, type Product } from "./api/client";
import {
  colorLabels,
  colorsOf,
  pageLabels,
  shelfOf,
  sideLabels,
} from "./labels";
import { outside, won } from "./LookCart";
import { HeartButton } from "./wish";

// 가격대는 [가장 싼 값, 가장 비싼 값]. 양 끝을 포함한다. 홈의 가격대별 상품
// (server/app/reco/storefront.py의 BANDS)과 같아야 한다
export const priceBands: [string, number?, number?][] = [
  ["3만원 이하", undefined, 30_000],
  ["3-5만원대", 30_001, 49_999],
  ["5-10만원대", 50_000, 99_999],
  ["10만원 이상", 100_000, undefined],
];

const sortLabels = {
  popular: "인기순",
  new: "신상품순",
  price_asc: "낮은 가격순",
  discount: "할인율순",
} satisfies Record<NonNullable<ListQuery["sort"]>, string>;

// 캔버스의 색 칩. 상품 그림의 색과 같다(server/app/catalog/virtual.py)
export const swatches: Record<keyof typeof colorLabels, string> = {
  black: "#202022",
  white: "#eeece6",
  gray: "#8b8d90",
  beige: "#d2be9c",
  brown: "#7a5238",
  khaki: "#7a7a52",
  navy: "#243052",
  blue: "#4a7bbe",
  green: "#428058",
  yellow: "#e8c448",
  orange: "#de7642",
  red: "#b42c34",
  pink: "#e08094",
  purple: "#7e568c",
};

/** 주소의 값이 아는 이름일 때만 쓴다. 손으로 고친 주소가 목록을 깨지 않게 */
export function known<T extends string>(
  labels: Record<T, string>,
  value: string | null,
) {
  return value && Object.hasOwn(labels, value) ? (value as T) : undefined;
}

export function price(value: string | null) {
  return value && /^\d{1,9}$/.test(value) ? Number(value) : undefined;
}

/** 실제 상품과 가상 입점사 상품의 수를 섞어 말하지 않는다 */
export function counts({
  total,
  real_total,
}: {
  total: number;
  real_total: number;
}) {
  const groups: [string, number][] = real_total
    ? [
        ["가상 입점사 상품", total - real_total],
        ["실제 상품", real_total],
      ]
    : [["상품", total]];
  return groups
    .filter(([, count]) => count > 0 || total === 0)
    .map(([name, count]) => `${name} ${count.toLocaleString("ko-KR")}개`)
    .join(" · ");
}

const cosmetics: unknown[] = ["beauty", "lip"];

/** 목록, 신상, 세일, 브랜드 홈은 조건만 다른 같은 화면이다 */
export function ProductList({ page }: { page?: "new" | "sale" }) {
  const { brand: brandHome } = useParams();
  const [params, setParams] = useSearchParams();
  const filters = {
    category: known(pageLabels, shelfOf(params.get("category") ?? "")),
    brand: brandHome ?? params.get("brand") ?? undefined,
    color: known(colorLabels, params.get("color")),
    min_price: price(params.get("min_price")),
    max_price: price(params.get("max_price")),
    in_stock: params.get("in_stock") === "true" || undefined,
    clothes_for: known(sideLabels, params.get("clothes_for")),
  };
  const defaultSort = page === "new" ? "new" : "popular";
  const sort = known(sortLabels, params.get("sort")) ?? defaultSort;
  const query: ListQuery = { ...filters, sort, sale: page === "sale" };

  const products = useInfiniteQuery({
    queryKey: ["products", query],
    queryFn: async ({ pageParam }) => {
      const { data } = await api.GET("/api/products", {
        params: { query: { ...query, offset: pageParam } },
      });
      if (!data) throw new Error("상품을 불러오지 못했어요");
      return data;
    },
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((sum, p) => sum + p.items.length, 0);
      return loaded < last.total ? loaded : undefined;
    },
    placeholderData: keepPreviousData,
  });
  const items = products.data?.pages.flatMap((p) => p.items);
  const first = products.data?.pages[0];

  /** 값이 없으면 그 조건을 뺀다. 조건은 주소에만 둔다 */
  function update(changes: Record<string, string | number | undefined>) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      if (value === undefined) next.delete(key);
      else next.set(key, String(value));
    }
    setParams(next);
  }

  const filtered = Object.entries(filters).some(
    ([key, value]) => value !== undefined && !(key === "brand" && brandHome),
  );
  const title =
    brandHome ??
    (page === "new" ? "신상" : page === "sale" ? "세일" : undefined) ??
    (filters.category ? pageLabels[filters.category] : "전체 상품");
  const categoryChoices = [undefined, ...navCategories];
  const colors = colorsOf(filters.category);
  /** 고른 색이 새 종류에 없으면 푼다. 안 그러면 보이지 않는 조건으로 0개가 된다 */
  const keptSide = (category: typeof filters.category) =>
    cosmetics.includes(category) ? undefined : filters.clothes_for;
  const keptColor = (category: typeof filters.category) =>
    filters.color && colorsOf(category).includes(filters.color)
      ? filters.color
      : undefined;

  return (
    <main className="mx-auto max-w-[1080px] px-4 py-5 md:grid md:grid-cols-[208px_minmax(0,1fr)] md:gap-10 md:py-8">
      <nav aria-label="상품 종류" className="hidden md:block">
        {categoryChoices.map((category) => (
          <button
            key={category ?? "all"}
            type="button"
            aria-pressed={filters.category === category}
            className="block h-11 w-full rounded-lg px-3 text-left text-sm aria-pressed:bg-neutral-100 aria-pressed:font-bold"
            onClick={() =>
              update({
                category,
                brand: undefined,
                color: keptColor(category),
                clothes_for: keptSide(category),
              })
            }
          >
            {category ? pageLabels[category] : "전체"}
          </button>
        ))}
      </nav>
      <div className="flex min-w-0 flex-col gap-4 md:gap-6">
        <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
          {title}
        </h1>
        <Chips label="상품 종류" className="md:hidden">
          {categoryChoices.map((category) => (
            <Chip
              key={category ?? "all"}
              pressed={filters.category === category}
              onClick={() =>
                update({
                  category,
                  brand: undefined,
                  color: keptColor(category),
                  clothes_for: keptSide(category),
                })
              }
            >
              {category ? pageLabels[category] : "전체"}
            </Chip>
          ))}
        </Chips>
        {filters.category === "beauty" && (
          <Link to="/cosmetics" className="self-start text-sm underline">
            넣고 뺄 성분으로 찾기
          </Link>
        )}
        {!cosmetics.includes(filters.category) && (
          <Chips label="성별">
            {(["female", "male"] as const).map((side) => (
              <Chip
                key={side}
                pressed={filters.clothes_for === side}
                onClick={() =>
                  update({
                    clothes_for:
                      filters.clothes_for === side ? undefined : side,
                  })
                }
              >
                {sideLabels[side]}
              </Chip>
            ))}
          </Chips>
        )}
        <Chips label="가격">
          {priceBands.map(([name, min, max]) => {
            const pressed =
              filters.min_price === min && filters.max_price === max;
            return (
              <Chip
                key={name}
                pressed={pressed}
                onClick={() =>
                  update({
                    min_price: pressed ? undefined : min,
                    max_price: pressed ? undefined : max,
                  })
                }
              >
                {name}
              </Chip>
            );
          })}
        </Chips>
        {!brandHome && !!first?.brands.length && (
          <Chips label="브랜드">
            {[...new Set([filters.brand ?? [], first.brands].flat())].map(
              (brand) => (
                <Chip
                  key={brand}
                  pressed={filters.brand === brand}
                  onClick={() =>
                    update({
                      brand: filters.brand === brand ? undefined : brand,
                    })
                  }
                >
                  {brand}
                </Chip>
              ),
            )}
          </Chips>
        )}
        {colors.length > 0 && (
          <Chips label="색">
            {colors.map((color) => (
              <Chip
                key={color}
                pressed={filters.color === color}
                onClick={() =>
                  update({
                    color: filters.color === color ? undefined : color,
                  })
                }
              >
                <span
                  aria-hidden="true"
                  className="mr-1.5 inline-block size-3 rounded-full border border-neutral-300 align-[-1px]"
                  style={{ background: swatches[color] }}
                />
                {colorLabels[color]}
              </Chip>
            ))}
          </Chips>
        )}
        {!brandHome && filters.brand && (
          <Link
            to={`/brands/${encodeURIComponent(filters.brand)}`}
            className="self-start text-sm underline"
          >
            {filters.brand} 브랜드 홈
          </Link>
        )}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Chip
              pressed={!!filters.in_stock}
              onClick={() =>
                update({ in_stock: filters.in_stock ? undefined : "true" })
              }
            >
              살 수 있는 상품만
            </Chip>
            {first && (
              <span role="status" className="text-sm text-neutral-600">
                {counts(first)}
              </span>
            )}
          </div>
          <label className="flex items-center gap-2 text-sm text-neutral-600">
            정렬
            <select
              className="h-11 rounded-xl border border-neutral-300 bg-white px-3 text-neutral-900"
              value={sort}
              onChange={(event) =>
                update({
                  sort:
                    event.target.value === defaultSort
                      ? undefined
                      : event.target.value,
                })
              }
            >
              {Object.entries(sortLabels)
                .filter(([key]) => key !== "new" || page === "new")
                .map(([key, name]) => (
                  <option key={key} value={key}>
                    {name}
                  </option>
                ))}
            </select>
          </label>
        </div>
        {products.isPending && <p role="status">불러오는 중이에요</p>}
        {products.isError && (
          <div role="alert">
            <p>상품을 불러오지 못했어요.</p>
            <button
              type="button"
              className={outlineButton}
              onClick={() => products.refetch()}
            >
              다시 불러오기
            </button>
          </div>
        )}
        {first?.total === 0 && (
          <div className="flex flex-col items-center gap-4 py-12 text-center">
            {filtered ? (
              <>
                <p className="text-lg font-bold">맞는 상품이 없어요</p>
                <button
                  type="button"
                  className={outlineButton}
                  onClick={() => {
                    const sorted = params.get("sort");
                    setParams(sorted ? { sort: sorted } : {});
                  }}
                >
                  필터 모두 풀기
                </button>
              </>
            ) : (
              <p>아직 상품이 없어요.</p>
            )}
          </div>
        )}
        <ul className="-mx-4 grid grid-cols-2 gap-x-0.5 gap-y-6 md:mx-0 md:grid-cols-3 md:gap-y-7">
          {items?.map((product, i) => (
            <ProductCard
              key={product.id}
              product={product}
              clicked={{ from: "list", position: i + 1 }}
            />
          ))}
        </ul>
        {products.hasNextPage && (
          <button
            type="button"
            className={`${outlineButton} self-center`}
            disabled={products.isFetchingNextPage}
            onClick={() => products.fetchNextPage()}
          >
            더 보기
          </button>
        )}
      </div>
    </main>
  );
}

export const navCategories = [
  "outer",
  "top",
  "bottom",
  "dress",
  "shoes",
  "bag",
  "hat",
  "beauty",
] as const;

export const outlineButton =
  "h-12 rounded-lg border border-neutral-300 px-5 text-[15px] font-bold";

export function Chips({
  label,
  className = "",
  children,
}: {
  label: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className={`flex gap-2 overflow-x-auto p-0.5 [scrollbar-width:none] md:flex-wrap ${className}`}
    >
      {children}
    </div>
  );
}

export function Chip({
  pressed,
  onClick,
  children,
}: {
  pressed: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      className="h-11 flex-none rounded-full border border-neutral-300 px-4 text-sm aria-pressed:border-neutral-900 aria-pressed:bg-neutral-900 aria-pressed:font-bold aria-pressed:text-white"
      onClick={onClick}
    >
      {children}
    </button>
  );
}

/** 할인율과 가격. 짧게 적을 때는 "원"과 정가를 눈에 보이지 않게 한다 */
export function Price({
  product: { list_price, price },
  compact = false,
}: {
  product: Product;
  compact?: boolean;
}) {
  const rate =
    list_price !== null && price !== null && list_price > price
      ? Math.round((1 - price / list_price) * 100)
      : 0;
  return (
    <p className="flex flex-wrap items-baseline gap-1 text-[15px] font-bold tabular-nums md:text-base">
      {rate > 0 && <span className="text-[#c81e5b]">{rate}%</span>}
      <span className={price === null ? "text-sm font-medium" : ""}>
        {compact && price !== null ? (
          <>
            {price.toLocaleString("ko-KR")}
            <span className="sr-only">원</span>
          </>
        ) : (
          won(price)
        )}
      </span>
      {rate > 0 && !compact && (
        <s className="text-xs font-normal text-neutral-500">
          {won(list_price)}
        </s>
      )}
    </p>
  );
}

export const badge =
  "rounded bg-neutral-100 px-1.5 py-1 text-[11px] leading-none font-semibold text-neutral-600";

export function ProductCard({
  product,
  clicked,
  rank,
  className = "",
  imageClassName = "aspect-[5/6]",
  compact = false,
  children,
}: {
  product: Product;
  clicked: Clicked;
  rank?: number;
  /** 홈의 작은 카드. 가격을 짧게 적는다 */
  compact?: boolean;
  className?: string;
  imageClassName?: string;
  /** 카드 아래에 덧붙이는 말 */
  children?: ReactNode;
}) {
  const { price, stock } = product;
  return (
    <li className={`relative min-w-0 ${className}`}>
      {rank && (
        <span className="pointer-events-none absolute top-0 left-0 z-[1] grid h-7 min-w-7 place-items-center bg-neutral-900 px-1.5 text-sm font-bold text-white">
          {rank}
          <span className="sr-only">위</span>
        </span>
      )}
      {/* 사진 위에 얹지만 링크 안에 버튼을 넣지 않는다 */}
      <HeartButton
        id={product.id}
        name={product.name}
        className="absolute top-0 right-0 z-[1] size-11"
      />
      <Link
        to={`/products/${product.id}`}
        state={clicked}
        className="block hover:opacity-80"
      >
        <div className={`overflow-hidden bg-[#e6e9ee] ${imageClassName}`}>
          {product.image_url && (
            <img
              src={product.image_url}
              alt=""
              loading="lazy"
              className="size-full object-cover"
            />
          )}
        </div>
        <div className="flex flex-col gap-1 px-1.5 pt-2 md:px-0.5">
          {product.brand && (
            <p className="text-[13px] font-bold">{product.brand}</p>
          )}
          <h2 className="truncate text-sm text-neutral-700">{product.name}</h2>
          <Price product={product} compact={compact} />
          <p className="min-h-5">
            {price === null ? null : outside(product) ? (
              <span className={badge}>판매처에서 구매</span>
            ) : stock === 0 ? (
              <span className={badge}>품절</span>
            ) : (
              stock < 4 && <span className={badge}>남은 수량 {stock}</span>
            )}
          </p>
        </div>
      </Link>
      {children}
    </li>
  );
}
