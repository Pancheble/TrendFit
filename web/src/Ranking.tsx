import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { api } from "./api/client";
import { pageLabels, shelfOf } from "./labels";
import { Chip, Chips, navCategories, ProductCard } from "./ProductList";
import { useSide } from "./side";

/** 만든 때와 언제 바뀌는지. 모아서 갱신하니 "실시간"이라고 하지 않는다 */
export function RankedAt({
  at,
  note = "1시간마다 갱신해요",
}: {
  at: string;
  note?: string;
}) {
  return (
    <p className="text-sm text-neutral-600">
      <time dateTime={at}>
        {new Date(at).toLocaleString("ko-KR", {
          month: "long",
          day: "numeric",
          hour: "numeric",
          minute: "2-digit",
        })}
      </time>{" "}
      기준 · {note}
    </p>
  );
}

/** 상품 목록의 인기순과 같은 순서에서, 점수가 있는 상품만 순위를 붙여 보인다 */
export function Ranking() {
  const [params, setParams] = useSearchParams();
  const category = navCategories.find(
    (c) => c === shelfOf(params.get("category") ?? ""),
  );
  const side = useSide();
  const clothes_for = category === "beauty" ? undefined : side;
  const ranking = useQuery({
    queryKey: ["ranking", category, clothes_for],
    queryFn: async () => {
      const { data } = await api.GET("/api/products", {
        params: { query: { ranked: true, category, clothes_for } },
      });
      if (!data) throw new Error("랭킹을 불러오지 못했어요");
      return data;
    },
  });
  const data = ranking.data;

  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 py-5 md:gap-8 md:py-8">
      <div className="flex flex-col gap-1.5">
        <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
          랭킹
        </h1>
        {data?.ranked_at && <RankedAt at={data.ranked_at} />}
      </div>
      <Chips label="상품 종류">
        {[undefined, ...navCategories].map((c) => (
          <Chip
            key={c ?? "all"}
            pressed={category === c}
            onClick={() => setParams(c ? { category: c } : {})}
          >
            {c ? pageLabels[c] : "전체"}
          </Chip>
        ))}
      </Chips>
      {ranking.isPending && <p role="status">불러오는 중이에요</p>}
      {ranking.isError && <p role="alert">랭킹을 불러오지 못했어요.</p>}
      {data?.items.length === 0 && (
        <div className="flex flex-col items-center gap-4 py-16 text-center">
          <p className="text-lg font-bold">
            {data.ranked_at
              ? "아직 순위를 매길 기록이 없어요"
              : "아직 랭킹을 만들기 전이에요"}
          </p>
          <Link
            to={category ? `/products?category=${category}` : "/products"}
            className="flex h-12 items-center rounded-lg bg-neutral-900 px-5 font-bold text-white"
          >
            상품 보러 가기
          </Link>
        </div>
      )}
      {!!data?.items.length && (
        <ol className="-mx-4 grid grid-cols-2 gap-x-0.5 gap-y-6 md:mx-0 md:grid-cols-6 md:gap-y-7">
          {data.items.map((product, i) => (
            <ProductCard
              key={product.id}
              product={product}
              clicked={{ from: "ranking", position: i + 1 }}
              rank={i + 1}
              // 1위는 모바일에서 한 줄, 3위까지는 데스크톱에서 크게
              className={i === 0 ? "col-span-2" : i < 3 ? "md:col-span-2" : ""}
              imageClassName={
                i === 0
                  ? "aspect-[5/4] md:aspect-square"
                  : i < 3
                    ? "aspect-[5/6] md:aspect-square"
                    : undefined
              }
            />
          ))}
        </ol>
      )}
    </main>
  );
}
