import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import {
  api,
  type PhotoTrend,
  type Trend,
  type TrendGraph,
} from "./api/client";
import { trendLabels } from "./labels";
import { ProductCard } from "./ProductList";
import { RankedAt } from "./Ranking";

const tabs = [
  ["now", "올해 뜨는 것"],
  ["season", "매년 이맘때"],
] as const;

const button =
  "h-12 rounded-lg border border-neutral-300 bg-white px-5 text-[15px] font-bold";

const day = (at: string) =>
  new Date(at).toLocaleDateString("ko-KR", {
    year: "numeric",
    month: "long",
    day: "numeric",
  });

/** 작년 같은 때보다 늘어난 비율. null은 작년에 거의 찾지 않던 말이다 */
const change = (percent: number | null) =>
  percent === null ? "새로 떠요" : `${percent > 0 ? "+" : ""}${percent}%`;

/** 사진 속 비중이 늘어난 만큼(%p) */
const grown = (photo: PhotoTrend) =>
  `+${(photo.share_now - photo.share_before).toFixed(1)}%p`;

/** 목록 한 줄. 검색량으로 판정한 키워드이거나 코디 사진에서 찾은 옷이다 */
type Entry = {
  name: string;
  label: string;
  side: string;
  products: Trend["products"];
} & ({ trend: Trend; photo?: never } | { photo: PhotoTrend; trend?: never });

const ofTrend = (trend: Trend): Entry => ({
  name: trend.keyword,
  label: trendLabels[trend.type],
  side: change(trend.year_on_year),
  products: trend.products,
  trend,
});

const ofPhoto = (photo: PhotoTrend): Entry => ({
  name: photo.name,
  label: photo.sure ? "코디 사진과 검색" : "코디 사진",
  side: grown(photo),
  products: photo.products,
  photo,
});

export function Trends() {
  const [chosen, setTab] = useState<(typeof tabs)[number][0] | null>(null);
  // 눌러서 고른 키워드. 누른 것만 그래프를 부른다(데이터랩에 하루 한도가 있다)
  const [picked, setPicked] = useState<string | null>(null);
  const trends = useQuery({
    queryKey: ["trends"],
    queryFn: async () => {
      const { data } = await api.GET("/api/trends");
      if (!data) throw new Error("트렌드를 불러오지 못했어요");
      return data;
    },
  });
  const data = trends.data;
  const photos = data?.photos ?? [];
  const judged = data?.items ?? [];
  // 올해 뜨는 것이 없는 날에는 빈 화면 대신 있는 쪽을 먼저 보인다
  const onlySeason =
    !photos.length &&
    !!judged.length &&
    judged.every((t) => t.type === "season");
  const tab = chosen ?? (onlySeason ? "season" : "now");
  const items =
    tab === "season"
      ? judged.filter((t) => t.type === "season").map(ofTrend)
      : [
          ...photos.map(ofPhoto),
          // 같은 옷이 양쪽에 있으면 사진에서 찾은 것 하나만 보인다
          ...judged
            .filter(
              (t) =>
                t.type !== "season" &&
                !photos.some((photo) => photo.name === t.keyword),
            )
            .map(ofTrend),
        ];
  const now = items.find((t) => t.name === picked) ?? items[0];

  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 py-5 md:gap-8 md:py-8">
      <div className="flex flex-col gap-1.5">
        <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
          트렌드
        </h1>
        <p className="text-[15px] break-keep text-neutral-600">
          SNS 코디 사진과 검색량으로 올해 뜨는 것과 매년 이맘때 찾는 것을 나눠
          봐요
        </p>
        {data?.judged_at && (
          <RankedAt at={data.judged_at} note="검색량은 하루 한 번 판정해요" />
        )}
      </div>
      {trends.isPending && <p role="status">불러오는 중이에요</p>}
      {trends.isError && !data && (
        <div role="alert" className="flex flex-col items-start gap-3">
          <p>트렌드를 불러오지 못했어요.</p>
          <button
            type="button"
            className={button}
            onClick={() => trends.refetch()}
          >
            다시 불러오기
          </button>
        </div>
      )}
      {data && !judged.length && !photos.length && (
        <p className="py-16 text-center text-lg font-bold break-keep">
          {data.judged_at
            ? "지금은 유행이라고 볼 키워드가 없어요"
            : "아직 트렌드를 판정하기 전이에요"}
        </p>
      )}
      {!!(judged.length || photos.length) && (
        <>
          <div className="flex gap-6 border-b border-neutral-200">
            {tabs.map(([key, name]) => (
              <button
                key={key}
                type="button"
                aria-pressed={tab === key}
                className="h-13 border-b-2 border-transparent text-base font-medium text-neutral-600 aria-pressed:border-neutral-900 aria-pressed:font-bold aria-pressed:text-neutral-900"
                onClick={() => {
                  setTab(key);
                  setPicked(null);
                }}
              >
                {name}
              </button>
            ))}
          </div>
          {!now && (
            <p className="py-16 text-center text-lg font-bold">
              {tab === "now"
                ? "지금은 올해 뜨는 것이 없어요"
                : "지금은 매년 이맘때 찾는 것이 없어요"}
            </p>
          )}
          {now && (
            <>
              <div className="grid items-start gap-6 md:grid-cols-[340px_minmax(0,1fr)] md:gap-9">
                <div className="flex flex-col gap-1">
                  <ol className="flex flex-col gap-1">
                    {items.map((t, i) => (
                      <li key={t.name}>
                        <button
                          type="button"
                          aria-pressed={t === now}
                          className="flex min-h-16 w-full items-center gap-4 rounded-lg px-3.5 text-left aria-pressed:bg-[#f0f2f4] md:min-h-19 md:px-4.5"
                          onClick={() => setPicked(t.name)}
                        >
                          <strong className="w-5 text-lg text-[#c81e5b]">
                            {i + 1}
                          </strong>
                          <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                            <strong className="text-base">{t.name}</strong>
                            <span className="text-[13px] text-neutral-600">
                              {t.label}
                            </span>
                          </span>
                          <strong className="text-[15px]">{t.side}</strong>
                        </button>
                      </li>
                    ))}
                  </ol>
                  <p className="mt-2 px-3.5 text-[13px] text-neutral-600 md:px-4.5">
                    오른쪽 숫자는 작년 이맘때와 비교한 거예요
                    {items.some((t) => t.photo) &&
                      ". %p는 코디 사진에서 차지하는 비중이 늘어난 만큼이에요"}
                  </p>
                </div>
                {now.photo ? (
                  <PhotoDetail photo={now.photo} />
                ) : (
                  <Detail
                    key={now.name}
                    trend={now.trend}
                    asked={picked === now.name}
                    ask={() => setPicked(now.name)}
                  />
                )}
              </div>
              <section className="flex flex-col gap-4">
                <h2 className="text-xl font-bold tracking-tight md:text-2xl">
                  {now.name} 관련 상품
                </h2>
                {now.products.length ? (
                  <ul className="-mx-4 grid grid-cols-2 gap-x-0.5 gap-y-6 md:mx-0 md:grid-cols-5 md:gap-y-7">
                    {now.products.map((product, i) => (
                      <ProductCard
                        key={product.id}
                        product={product}
                        clicked={{ from: "trend", position: i + 1 }}
                      />
                    ))}
                  </ul>
                ) : (
                  <p className="text-neutral-600">
                    아직 등록된 관련 상품이 없어요
                  </p>
                )}
              </section>
            </>
          )}
        </>
      )}
    </main>
  );
}

function PhotoDetail({ photo }: { photo: PhotoTrend }) {
  const top = Math.max(photo.share_before, photo.share_now) || 1;
  const bars = [
    ["작년", photo.share_before, "bg-[#8b9099]"],
    ["올해", photo.share_now, "bg-[#c81e5b]"],
  ] as const;

  return (
    <article className="flex min-w-0 flex-col gap-4 rounded-[10px] bg-[#f0f2f4] p-4 md:p-6">
      <div className="flex flex-col gap-2">
        <span className="self-start rounded-lg bg-white px-2.5 py-1.5 text-[13px] font-bold">
          코디 사진에서 늘었어요
        </span>
        <h2 className="text-[28px] font-bold tracking-tight md:text-[38px]">
          {photo.name}
        </h2>
        <p className="text-[15px] break-keep">
          SNS 코디 사진에서 차지하는 비중이 작년 {photo.share_before}%에서 올해{" "}
          {photo.share_now}%로 늘었어요
        </p>
        {photo.sure && (
          <p className="text-[15px] break-keep">
            검색량도 다른 옷보다 강한 편이에요
          </p>
        )}
        <p className="text-[13px] text-neutral-600">
          {day(photo.judged_at)}에 판정했어요
        </p>
      </div>
      <dl className="flex flex-col gap-3 rounded-lg bg-white p-4">
        {bars.map(([name, share, color]) => (
          <div key={name} className="flex items-center gap-3 text-[15px]">
            <dt className="w-8 shrink-0">{name}</dt>
            <dd className="flex min-w-0 flex-1 items-center gap-3">
              <span className="flex-1">
                <span
                  aria-hidden="true"
                  className={`block h-5 rounded ${color}`}
                  style={{ width: `${(share / top) * 100}%` }}
                />
              </span>
              <strong className="w-14 shrink-0 text-right">{share}%</strong>
            </dd>
          </div>
        ))}
      </dl>
      <p className="text-[13px] break-keep text-neutral-600">
        작년과 올해 같은 기간의 Instagram, YouTube 코디 게시물을 모아 견줬어요.
        올해는 게시물 {photo.posts}개에 나왔어요. 일부만 모은 값이라 실제 유행과
        다를 수 있어요.
      </p>
    </article>
  );
}

function Detail({
  trend,
  asked,
  ask,
}: {
  trend: Trend;
  asked: boolean;
  ask: () => void;
}) {
  const graph = useQuery({
    queryKey: ["trend-graph", trend.keyword],
    enabled: asked,
    // 볼 때마다 데이터랩에 묻는 것이라 저절로 다시 부르지 않는다
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/trends/{keyword}/graph", {
        params: { path: { keyword: trend.keyword } },
      });
      if (!data) {
        const detail = (error as { detail?: unknown } | undefined)?.detail;
        throw new Error(
          typeof detail === "string" ? detail : "그래프를 불러오지 못했어요",
        );
      }
      return data;
    },
  });

  return (
    <article className="flex min-w-0 flex-col gap-4 rounded-[10px] bg-[#f0f2f4] p-4 md:p-6">
      <div className="flex flex-col gap-2">
        <span className="self-start rounded-lg bg-white px-2.5 py-1.5 text-[13px] font-bold">
          {trendLabels[trend.type]}
        </span>
        <h2 className="text-[28px] font-bold tracking-tight md:text-[38px]">
          {trend.keyword}
        </h2>
        <p className="text-[15px] break-keep">{trend.reason}</p>
        <p className="text-[15px] font-bold">
          {trend.year_on_year === null
            ? "작년 이맘때는 거의 찾지 않았어요"
            : `작년 이맘때보다 ${change(trend.year_on_year)}`}
        </p>
        <p className="text-[13px] text-neutral-600">
          {day(trend.judged_at)}에 판정했어요
        </p>
      </div>
      {graph.data ? (
        <Graph graph={graph.data} />
      ) : graph.isFetching ? (
        <p role="status">그래프를 불러오는 중이에요</p>
      ) : graph.isError ? (
        <div role="alert" className="flex flex-col items-start gap-3">
          <p>{graph.error.message}</p>
          <button
            type="button"
            className={button}
            onClick={() => {
              ask();
              graph.refetch();
            }}
          >
            다시 불러오기
          </button>
        </div>
      ) : (
        <button type="button" className={`${button} self-start`} onClick={ask}>
          그래프 보기
        </button>
      )}
    </article>
  );
}

const WIDTH = 600;
const HEIGHT = 200;

/** 계절을 뺀 주간 검색량. 100은 1년 전 한 해의 평균이다 */
function Graph({ graph }: { graph: TrendGraph }) {
  const { points } = graph;
  const first = points[0]!;
  const last = points[points.length - 1]!;
  const peak = points.reduce((a, b) => (b.value > a.value ? b : a));
  const top = Math.max(100, peak.value) * 1.05;
  const x = (i: number) => (i / Math.max(1, points.length - 1)) * WIDTH;
  const y = (value: number) => HEIGHT - (value / top) * HEIGHT;
  const summary = `${day(first.week)}부터 ${day(last.week)}까지예요. ${day(first.week)} 주는 ${first.value}, 가장 높았던 ${day(peak.week)} 주는 ${peak.value}, 마지막 ${day(last.week)} 주는 ${last.value}이에요.`;

  return (
    <figure className="flex flex-col gap-2">
      <div className="rounded-lg bg-white p-3">
        <svg
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          preserveAspectRatio="none"
          role="img"
          aria-label={`${graph.keyword} 검색량 그래프. ${summary}`}
          className="h-44 w-full overflow-visible md:h-52"
        >
          <line
            x1="0"
            x2={WIDTH}
            y1={y(0)}
            y2={y(0)}
            stroke="#d4d4d4"
            vectorEffect="non-scaling-stroke"
          />
          <line
            x1="0"
            x2={WIDTH}
            y1={y(100)}
            y2={y(100)}
            stroke="#8b9099"
            strokeDasharray="4 4"
            vectorEffect="non-scaling-stroke"
          />
          <polyline
            points={points.map((p, i) => `${x(i)},${y(p.value)}`).join(" ")}
            fill="none"
            stroke="#c81e5b"
            strokeWidth="2"
            strokeLinejoin="round"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
        <div className="flex justify-between pt-1 text-xs text-neutral-500">
          <span>{day(first.week)}</span>
          <span>{day(last.week)}</span>
        </div>
      </div>
      <figcaption className="flex flex-col gap-1 text-[13px] break-keep text-neutral-600">
        <p>{summary}</p>
        <p>
          계절을 뺀 값이에요. 점선(100)은 1년 전 한 해의 평균이에요. 그때 거의
          찾지 않던 말은 가장 컸던 때를 100으로 잡아요.
        </p>
      </figcaption>
    </figure>
  );
}
