// 신상. 새 상품이 들어온 브랜드부터 브랜드마다 한 줄씩 보인다
import { useInfiniteQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api } from "./api/client";
import { outlineButton, ProductCard } from "./ProductList";
import { useSide } from "./side";

export function NewArrivals() {
  const clothes_for = useSide();
  const groups = useInfiniteQuery({
    queryKey: ["new-by-brand", clothes_for],
    queryFn: async ({ pageParam }) => {
      const { data } = await api.GET("/api/products/new-by-brand", {
        params: { query: { clothes_for, offset: pageParam } },
      });
      if (!data) throw new Error("신상을 불러오지 못했어요");
      return data;
    },
    initialPageParam: 0,
    getNextPageParam: (last) => last.next_offset,
  });
  const rows = groups.data?.pages.flatMap((p) => p.groups);

  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-8 px-4 py-5 pb-24 md:py-8">
      <h1 className="sr-only">신상</h1>
      {groups.isLoading && <p role="status">불러오는 중이에요</p>}
      {groups.isError && (
        <div role="alert" className="flex flex-col items-start gap-3">
          <p>신상을 불러오지 못했어요.</p>
          <button
            type="button"
            className={outlineButton}
            onClick={() => groups.refetch()}
          >
            다시 불러오기
          </button>
        </div>
      )}
      {rows?.length === 0 && <p>아직 상품이 없어요.</p>}
      {rows?.map(({ brand, items }) => (
        <section key={brand} className="flex min-w-0 flex-col gap-3">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-lg font-bold">{brand} 신상</h2>
            <Link
              to={`/brands/${encodeURIComponent(brand)}`}
              aria-label={`${brand} 더보기`}
              className="flex min-h-11 flex-none items-center text-sm text-neutral-700"
            >
              더보기 ›
            </Link>
          </div>
          <ul className="-mx-4 flex gap-0.5 overflow-x-auto px-4 [scrollbar-width:none] md:mx-0 md:grid md:grid-cols-6 md:px-0">
            {items.map((product, i) => (
              <ProductCard
                key={product.id}
                product={product}
                clicked={{ from: "list", position: i + 1 }}
                className="w-40 flex-none md:w-auto"
              >
                <span className="pointer-events-none absolute top-1.5 left-1.5 grid size-5 place-items-center rounded bg-neutral-700 text-[11px] font-bold text-white">
                  N<span className="sr-only">신상</span>
                </span>
              </ProductCard>
            ))}
          </ul>
        </section>
      ))}
      {groups.hasNextPage && (
        <button
          type="button"
          className={`${outlineButton} self-center`}
          disabled={groups.isFetchingNextPage}
          onClick={() => groups.fetchNextPage()}
        >
          브랜드 더 보기
        </button>
      )}
    </main>
  );
}
