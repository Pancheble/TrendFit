import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { fetchMe } from "./Account";
import { api, type Home as HomeData } from "./api/client";
import { evidenceText, trendText } from "./evidence";
import {
  Bands,
  Banner,
  Beauty,
  Looks,
  Outers,
  Section,
  Shortcuts,
  TopRanking,
} from "./HomeSections";
import { ProductCard } from "./ProductList";
import { RankedAt } from "./Ranking";
import { useSide } from "./side";

type Tab = HomeData["tabs"][number];

const note =
  "flex flex-col gap-1 px-1.5 text-xs break-keep text-neutral-600 md:px-0.5";

/** 가운데의 "나를 위한 추천"만 사람마다 다르고, 나머지는 모두에게 같다 */
export function Home() {
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const clothes_for = useSide();
  const home = useQuery({
    // 로그인하거나 로그아웃하면 다른 홈이다
    queryKey: ["home", me.data?.id, clothes_for],
    // 로그인했는지 알기 전에 불러 두 번 받지 않게 한다. 확인에 실패하면 그냥 보인다
    enabled: !me.isPending,
    queryFn: async () => {
      const { data } = await api.GET("/api/home", {
        params: { query: { clothes_for } },
      });
      if (!data) throw new Error("홈을 불러오지 못했어요");
      return data;
    },
  });
  const storefront = useQuery({
    queryKey: ["storefront", clothes_for],
    queryFn: async () => {
      const { data } = await api.GET("/api/home/storefront", {
        params: { query: { clothes_for } },
      });
      if (!data) throw new Error("홈을 불러오지 못했어요");
      return data;
    },
  });
  const store = storefront.data;

  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-10 px-4 py-5 md:gap-16">
      <h1 className="sr-only">홈</h1>
      {(home.isPending || storefront.isPending) && (
        <p role="status">불러오는 중이에요</p>
      )}
      {(home.isError || storefront.isError) && (
        <div role="alert" className="flex flex-col items-start gap-3">
          <p>홈을 불러오지 못했어요.</p>
          <button
            type="button"
            className="h-12 rounded-lg border border-neutral-300 px-5 text-[15px] font-bold"
            onClick={() => {
              if (home.isError) home.refetch();
              if (storefront.isError) storefront.refetch();
            }}
          >
            다시 불러오기
          </button>
        </div>
      )}
      {store && (
        <div className="flex min-w-0 flex-col gap-6">
          <div className="flex min-w-0 flex-col gap-7 md:flex-row">
            <Banner store={store} />
            {store.ranking.length > 0 && <TopRanking store={store} />}
          </div>
          {store.shortcuts.length > 0 && <Shortcuts items={store.shortcuts} />}
        </div>
      )}
      {store && <Looks looks={store.looks} />}
      {home.data && (
        <ForMe
          tabs={home.data.tabs}
          signedIn={!!me.data}
          counted={!!home.data.popular.items.length}
        />
      )}
      {!!store?.bands.length && <Bands bands={store.bands} />}
      {!!store?.outers.items.length && <Outers outers={store.outers} />}
      {!!store?.beauty.items.length && <Beauty beauty={store.beauty} />}
    </main>
  );
}

const ROW = 7;
const STEP = 2 * ROW;

/** 옷과 뷰티를 한 목록으로. 한 줄(7개)의 마지막이 뷰티다. 옷이 모자라면 뷰티로 채운다 */
function mixed(tabs: Tab[]) {
  const of = (tab: Tab["tab"]) => tabs.find((t) => t.tab === tab)?.items ?? [];
  const clothes = of("clothes");
  const beauty = of("makeup").slice(
    0,
    Math.max(Math.ceil(clothes.length / (ROW - 1)), STEP - clothes.length),
  );
  const items: Tab["items"] = [];
  while (clothes.length > 0 || beauty.length > 0)
    items.push(...clothes.splice(0, ROW - 1), ...beauty.splice(0, 1));
  return items;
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
  const [shown, setShown] = useState(STEP);
  const items = mixed(tabs.map((tab) => ({ ...tab, items: [...tab.items] })));
  const personal = tabs.some((tab) => tab.personal);
  const computed_at = tabs.find((tab) => tab.personal)?.computed_at;
  const trendy = items.some((item) => item.trend);
  const order = trendy
    ? "유행하는 상품부터 인기순으로"
    : counted
      ? "인기순으로"
      : "새로 들어온 순서로";

  return (
    <Section
      title="나를 위한 추천"
      note={
        <>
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
          {computed_at && (
            <RankedAt at={computed_at} note="찜하거나 사면 다시 골라요" />
          )}
        </>
      }
    >
      {items.length === 0 && (
        <p>
          {signedIn
            ? "더 추천할 상품이 없어요. 이미 사거나 찜한 상품은 빼고 보여 드려요."
            : "아직 추천할 상품이 없어요."}
        </p>
      )}
      <ul
        className={`-mx-4 grid grid-cols-3 gap-x-0.5 gap-y-5 md:mx-0 md:grid-cols-7 md:gap-y-7 ${shown === STEP ? "max-md:[&>li:nth-child(n+13)]:hidden" : ""}`}
      >
        {items.slice(0, shown).map(({ product, reasons, trend }, i) => (
          <ProductCard
            key={product.id}
            product={product}
            clicked={{ from: "home", position: i + 1 }}
            compact
          >
            {(personal || trendy) && (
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
                {trend && <p>{trendText(trend)}</p>}
                {!reasons.length && !trend && <p>인기순으로 골랐어요</p>}
              </div>
            )}
          </ProductCard>
        ))}
      </ul>
      {items.length > shown && (
        <button
          type="button"
          className="h-12 rounded-lg border border-neutral-300 text-[15px] font-bold"
          onClick={() => setShown(shown + STEP)}
        >
          추천 상품 더보기
        </button>
      )}
    </Section>
  );
}
