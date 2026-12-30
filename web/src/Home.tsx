import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { fetchMe } from "./Account";
import { api, type Home as HomeData } from "./api/client";
import { evidenceText, trendText } from "./evidence";
import { homeTabLabels } from "./labels";
import { Chip, Chips, ProductCard } from "./ProductList";
import { RankedAt } from "./Ranking";

type Tab = HomeData["tabs"][number];

const grid =
  "-mx-4 grid grid-cols-3 gap-x-0.5 gap-y-5 md:mx-0 md:grid-cols-7 md:gap-y-7";

const note =
  "flex flex-col gap-1 px-1.5 text-xs break-keep text-neutral-600 md:px-0.5";

/** 유행하는 키워드 때문인지, 인기 덕분인지 */
const why = (trend: string | null) =>
  trend ? trendText(trend) : "인기순으로 골랐어요";

/** 위쪽은 모두에게 같은 유행과 인기 상품, 아래쪽은 탭마다 다른 추천이다 */
export function Home() {
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const home = useQuery({
    // 로그인하거나 로그아웃하면 다른 홈이다
    queryKey: ["home", me.data?.id],
    // 로그인했는지 알기 전에 불러 두 번 받지 않게 한다. 확인에 실패하면 그냥 보인다
    enabled: !me.isPending,
    queryFn: async () => {
      const { data } = await api.GET("/api/home");
      if (!data) throw new Error("홈을 불러오지 못했어요");
      return data;
    },
  });
  const popular = home.data?.popular;
  const trendy = popular?.items.some((product) => product.trend);

  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-10 px-4 py-5 md:gap-13 md:py-8">
      <h1 className="sr-only">홈</h1>
      {home.isPending && <p role="status">불러오는 중이에요</p>}
      {home.isError && (
        <div role="alert" className="flex flex-col items-start gap-3">
          <p>홈을 불러오지 못했어요.</p>
          <button
            type="button"
            className="h-12 rounded-lg border border-neutral-300 px-5 text-[15px] font-bold"
            onClick={() => home.refetch()}
          >
            다시 불러오기
          </button>
        </div>
      )}
      {!!popular?.items.length && (
        <section className="flex flex-col gap-4">
          <div className="flex items-end justify-between gap-3">
            <div className="flex flex-col gap-1">
              <h2 className="text-xl font-bold">
                {trendy ? "지금 유행하는 상품" : "지금 인기 있는 상품"}
              </h2>
              {popular.judged_at ? (
                <RankedAt
                  at={popular.judged_at}
                  note="유행은 하루 한 번 판정해요"
                />
              ) : (
                popular.ranked_at && <RankedAt at={popular.ranked_at} />
              )}
            </div>
            <Link
              to={trendy ? "/trends" : "/ranking"}
              className="flex min-h-11 flex-none items-center text-sm"
            >
              전체보기 ›
            </Link>
          </div>
          <ul className={`${grid} max-md:[&>li:nth-child(n+7)]:hidden`}>
            {popular.items.map((product, i) => (
              <ProductCard
                key={product.id}
                product={product}
                clicked={{ from: "home_popular", position: i + 1 }}
              >
                {trendy && <p className={note}>{why(product.trend)}</p>}
              </ProductCard>
            ))}
          </ul>
        </section>
      )}
      {home.data && (
        <ForMe
          tabs={home.data.tabs}
          signedIn={!!me.data}
          counted={!!popular?.items.length}
        />
      )}
    </main>
  );
}

function ForMe({
  tabs,
  signedIn,
  counted,
}: {
  tabs: Tab[];
  signedIn: boolean;
  counted: boolean; // 인기를 셀 기록이 있는지
}) {
  const [picked, setPicked] = useState<Tab["tab"]>("clothes");
  // 상품이 없는 종류의 탭은 서버가 뺄 수 있다
  const tab = tabs.find((t) => t.tab === picked) ?? tabs[0];
  if (!tab) return <p>아직 추천할 상품이 없어요.</p>;
  const { items, personal, computed_at } = tab;
  const trendy = items.some((item) => item.trend);
  const order = trendy
    ? "유행하는 상품부터 인기순으로"
    : counted
      ? "인기순으로"
      : "새로 들어온 순서로";

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="text-xl font-bold">나를 위한 추천</h2>
        <p className="text-sm break-keep text-neutral-600">
          {personal ? (
            <>
              찜하고, 사고, 고른 걸 보고 골랐어요.{" "}
              <Link to="/profile" className="underline">
                기억하고 있는 것 보기
              </Link>
            </>
          ) : signedIn ? (
            `지금은 ${order} 보여 드려요. 찜하거나 사면 조금 뒤에 달라져요.`
          ) : trendy || !counted ? (
            `지금은 ${order} 보여 드려요. 로그인하고 찜하거나 사면 달라져요.`
          ) : (
            "지금은 인기순이에요. 로그인하고 찜하거나 사면 달라져요."
          )}
        </p>
        {personal && computed_at && (
          <RankedAt at={computed_at} note="찜하거나 사면 다시 골라요" />
        )}
      </div>
      <Chips label="추천 종류">
        {tabs.map(({ tab: name }) => (
          <Chip
            key={name}
            pressed={name === tab.tab}
            onClick={() => setPicked(name)}
          >
            {homeTabLabels[name]}
          </Chip>
        ))}
      </Chips>
      {items.length === 0 && (
        <p>
          {signedIn
            ? "더 추천할 상품이 없어요. 이미 사거나 찜한 상품은 빼고 보여 드려요."
            : "아직 추천할 상품이 없어요."}
        </p>
      )}
      <ul className={`${grid} max-md:[&>li:nth-child(n+10)]:hidden`}>
        {items.map(({ product, reasons, trend }, i) => (
          <ProductCard
            key={product.id}
            product={product}
            clicked={{ from: "home", position: i + 1 }}
          >
            {personal && (
              <div className={note}>
                {reasons.map((reason) => (
                  <p key={reason.source}>
                    {evidenceText(
                      // 그 상품 자체를 골랐거나 봤으면 속성을 견줄 것이 없다
                      reason.after === product.name
                        ? { ...reason, after: "이 상품", attributes: [] }
                        : reason,
                    )}
                  </p>
                ))}
                {reasons.length === 0 && <p>인기순으로 골랐어요</p>}
              </div>
            )}
            {trendy && <p className={note}>{why(trend)}</p>}
          </ProductCard>
        ))}
      </ul>
    </section>
  );
}
