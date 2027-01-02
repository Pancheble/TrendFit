// 세일. 가로로 넘기는 특가 줄, 브랜드 특가 묶음, 브랜드별 특가, 전체 특가 순서다.
// 남은 수량이나 끝나는 시각은 받은 적이 없어서 만들지 않는다
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { api, type ListQuery, type Product } from "./api/client";
import { Section } from "./HomeSections";
import {
  Chip,
  Chips,
  counts,
  outlineButton,
  Price,
  ProductCard,
} from "./ProductList";
import { useSide } from "./side";

const ROW = 10; // 첫 줄과 브랜드 줄
const BUNDLES = 6;
const IN_BUNDLE = 4; // 크게 하나, 작게 셋

function useSale(query: ListQuery) {
  const clothes_for = useSide();
  const all: ListQuery = { sale: true, ...query, clothes_for };
  return useQuery({
    queryKey: ["sale", all],
    queryFn: async () => {
      const { data } = await api.GET("/api/products", {
        params: { query: all },
      });
      if (!data) throw new Error("세일 상품을 불러오지 못했어요");
      return data;
    },
  });
}

/** 한 브랜드의 특가가 IN_BUNDLE개 넘게 모이면 묶음이 된다 */
function bundlesOf(items: Product[]) {
  const brands = new Map<string, Product[]>();
  for (const item of items) {
    if (!item.brand || !item.image_url) continue;
    const mine = brands.get(item.brand) ?? [];
    if (!mine.some((one) => one.id === item.id)) mine.push(item);
    brands.set(item.brand, mine);
  }
  return [...brands]
    .filter(([, mine]) => mine.length >= IN_BUNDLE)
    .slice(0, BUNDLES);
}

function Strip({ items }: { items: Product[] }) {
  return (
    <ul className="-mx-4 flex gap-0.5 overflow-x-auto px-4 [scrollbar-width:thin] md:mx-0 md:px-0">
      {items.map((product, i) => (
        <ProductCard
          key={product.id}
          product={product}
          clicked={{ from: "list", position: i + 1 }}
          className="w-40 flex-none md:w-52"
        />
      ))}
    </ul>
  );
}

function Bundle({ brand, items }: { brand: string; items: Product[] }) {
  const [main, ...rest] = items as [Product, ...Product[]];
  return (
    <li className="w-72 flex-none overflow-hidden rounded-xl border border-neutral-200 md:w-80">
      <Link
        to={`/products/${main.id}`}
        aria-label={`${brand} ${main.name}`}
        className="block aspect-[5/4] bg-[#e6e9ee] hover:opacity-80"
      >
        <img
          src={main.image_url!}
          alt=""
          loading="lazy"
          className="size-full object-cover"
        />
      </Link>
      <div className="flex flex-col gap-2 p-3">
        <Link
          to={`/brands/${encodeURIComponent(brand)}`}
          className="font-bold underline"
        >
          {brand}
        </Link>
        <ul className="flex flex-col gap-2">
          {rest.slice(0, IN_BUNDLE - 1).map((product) => (
            <li key={product.id}>
              <Link
                to={`/products/${product.id}`}
                className="flex items-center gap-3 hover:opacity-80"
              >
                <img
                  src={product.image_url!}
                  alt=""
                  loading="lazy"
                  className="size-14 flex-none bg-[#e6e9ee] object-cover"
                />
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="truncate text-sm">{product.name}</span>
                  <Price product={product} compact />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </li>
  );
}

export function Sale() {
  const side = useSide();
  const top = useSale({ sort: "discount" });
  const popular = useSale({ sort: "popular" });
  const [picked, setPicked] = useState<string>();
  const brands = popular.data?.brands ?? [];
  // 남녀를 바꿔 그 브랜드가 없어지면 첫 브랜드를 보인다
  const brand = brands.find((one) => one === picked) ?? brands[0];
  const ofBrand = useSale({ sort: "discount", brand });

  const all = useInfiniteQuery({
    queryKey: ["sale", "all", side],
    queryFn: async ({ pageParam }) => {
      const { data } = await api.GET("/api/products", {
        params: {
          query: {
            sale: true,
            sort: "popular",
            clothes_for: side,
            offset: pageParam,
          },
        },
      });
      if (!data) throw new Error("세일 상품을 불러오지 못했어요");
      return data;
    },
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((sum, p) => sum + p.items.length, 0);
      return loaded < last.total ? loaded : undefined;
    },
  });

  const first = all.data?.pages[0];
  const items = all.data?.pages.flatMap((p) => p.items) ?? [];
  const bundles = bundlesOf([
    ...(top.data?.items ?? []),
    ...(popular.data?.items ?? []),
  ]);

  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-10 px-4 py-5 pb-24 md:gap-14 md:py-8">
      <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
        세일
      </h1>
      {all.isPending && <p role="status">불러오는 중이에요</p>}
      {all.isError && (
        <div role="alert" className="flex flex-col items-start gap-3">
          <p>세일 상품을 불러오지 못했어요.</p>
          <button
            type="button"
            className={outlineButton}
            onClick={() => all.refetch()}
          >
            다시 불러오기
          </button>
        </div>
      )}
      {first?.total === 0 && <p>지금은 세일하는 상품이 없어요.</p>}
      {!!top.data?.items.length && (
        <Section title="할인율 높은 특가">
          <Strip items={top.data.items.slice(0, ROW)} />
        </Section>
      )}
      {bundles.length > 0 && (
        <Section title="브랜드 특가 모음">
          <ul className="-mx-4 flex gap-3 overflow-x-auto px-4 [scrollbar-width:thin] md:mx-0 md:px-0">
            {bundles.map(([name, mine]) => (
              <Bundle key={name} brand={name} items={mine} />
            ))}
          </ul>
        </Section>
      )}
      {brand && (
        <Section
          title="브랜드별 특가"
          more={`/brands/${encodeURIComponent(brand)}`}
        >
          <Chips label="브랜드" className="md:!flex-nowrap md:!overflow-x-auto">
            {brands.map((one) => (
              <Chip
                key={one}
                pressed={one === brand}
                onClick={() => setPicked(one)}
              >
                {one}
              </Chip>
            ))}
          </Chips>
          {ofBrand.data && <Strip items={ofBrand.data.items.slice(0, ROW)} />}
        </Section>
      )}
      {items.length > 0 && first && (
        <Section title="전체 특가">
          <p role="status" className="text-sm text-neutral-600">
            {counts(first)}
          </p>
          <ul className="-mx-4 grid grid-cols-2 gap-x-0.5 gap-y-6 md:mx-0 md:grid-cols-5">
            {items.map((product, i) => (
              <ProductCard
                key={product.id}
                product={product}
                clicked={{ from: "list", position: i + 1 }}
              />
            ))}
          </ul>
          {all.hasNextPage && (
            <button
              type="button"
              className={`${outlineButton} self-center`}
              disabled={all.isFetchingNextPage}
              onClick={() => all.fetchNextPage()}
            >
              더 보기
            </button>
          )}
        </Section>
      )}
    </main>
  );
}
