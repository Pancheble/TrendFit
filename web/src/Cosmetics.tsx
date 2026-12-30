import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import {
  api,
  type CosmeticChange,
  type CosmeticConditions,
  type Recommendation,
} from "./api/client";
import { cosmeticLabels, skinTypeLabels } from "./labels";
import { Chip, Chips, ProductCard } from "./ProductList";
import { Pill } from "./Search";

const skinTypes = Object.keys(
  skinTypeLabels,
) as (keyof typeof skinTypeLabels)[];
const unstated = "초록에 없음";
const note = "text-sm break-keep text-neutral-600";

/** 바뀐 조건을 보내거나, 같은 조건의 다음 상품을 부른다 */
type Turn = { changes?: CosmeticChange[]; said?: string; offset?: number };

/** 피부 타입과 넣고 뺄 성분으로 화장품을 찾는다. 대화로 찾기(#66)도 같은 조건을 쓴다 */
export function Cosmetics() {
  const [data, setData] = useState<Recommendation>();
  // 조건을 고치는 규칙은 서버에만 둔다. 화면은 받은 조건을 들고 있다가 바뀐 것만 보낸다
  const latest = useRef<CosmeticConditions>({ include: [], exclude: [] });
  const turn = useMutation({
    // 한 번에 하나씩 보낸다. 빠르게 눌러도 앞의 답을 받은 조건에 이어서 고친다
    scope: { id: "cosmetics" },
    mutationFn: async ({ changes = [], said = "", offset = 0 }: Turn) => {
      const { data } = await api.POST("/api/cosmetics/recommendations", {
        body: { conditions: latest.current, changes, said, offset },
      });
      if (!data) throw new Error("화장품을 불러오지 못했어요");
      return data;
    },
    onSuccess: (next, { offset }) => {
      latest.current = next.conditions;
      setData((before) =>
        before && offset
          ? { ...next, items: [...before.items, ...next.items] }
          : next,
      );
    },
  });
  const { mutate } = turn;
  useEffect(() => mutate({}), [mutate]);
  const conditions = data?.conditions;
  const change = (...changes: CosmeticChange[]) => mutate({ changes });

  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 py-5 md:gap-8 md:py-8">
      <div className="flex flex-col gap-1.5">
        <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
          성분으로 찾기
        </h1>
        <p className={note}>
          전성분을 확인한 화장품만 보여 드려요. 효과는 말하지 않아요. 전성분에
          적지 않아도 되는 아주 적은 양의 성분은 알 수 없어요.
        </p>
      </div>
      <Say
        pending={turn.isPending}
        unknown={data?.unknown ?? []}
        onSay={(said) => mutate({ said })}
      />
      <fieldset
        className="flex min-w-0 flex-col gap-4"
        aria-busy={turn.isPending}
      >
        <legend className="sr-only">조건</legend>
        {/* 종류는 "크림", "샴푸"처럼 말로 고른다 */}
        {conditions?.category && (
          <ul aria-label="고른 종류" className="flex">
            <Pill
              name={cosmeticLabels[conditions.category]}
              onRemove={() => change({ op: "category", value: undefined })}
            >
              <span className="pl-4">
                {cosmeticLabels[conditions.category]}
              </span>
            </Pill>
          </ul>
        )}
        <div className="flex flex-col gap-2">
          <Chips label="피부 타입">
            {skinTypes.map((skin) => {
              const on = conditions?.skin_type === skin;
              return (
                <Chip
                  key={skin}
                  pressed={on}
                  onClick={() =>
                    change({ op: "skin_type", value: on ? undefined : skin })
                  }
                >
                  {skinTypeLabels[skin]}
                </Chip>
              );
            })}
          </Chips>
          <p className={note}>
            피부 타입은 순서를 정할 때만 쓰고, 상품을 빼지 않아요.
          </p>
        </div>
        <Search onPick={(op, value) => change({ op, value })} />
        {!!data?.terms.length && (
          <ul aria-label="고른 성분" className="flex flex-wrap gap-2">
            {data.terms.map((term) => {
              const wanted = data.conditions.include?.includes(term.key);
              return (
                <li key={term.key}>
                  <button
                    type="button"
                    aria-label={`${term.name} ${wanted ? "넣기" : "빼기"} 조건 지우기`}
                    title={term.ingredients.join(", ")}
                    className="flex h-11 items-center gap-2 rounded-full border border-neutral-900 px-4 text-sm font-bold"
                    onClick={() => change({ op: "forget", value: term.key })}
                  >
                    <span>
                      {term.name} {wanted ? "넣기" : "빼기"}
                    </span>
                    <span aria-hidden="true">×</span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </fieldset>
      {turn.isError && (
        <div role="alert">
          <p>{turn.error.message}</p>
          <button
            type="button"
            className="mt-2 h-11 rounded-lg border border-neutral-300 px-4 text-sm font-bold"
            onClick={() => mutate(turn.variables ?? {})}
          >
            다시 불러오기
          </button>
        </div>
      )}
      {!data && turn.isPending && <p role="status">불러오는 중이에요</p>}
      {data && <Results data={data} />}
      {data && data.items.length < data.total && (
        <button
          type="button"
          disabled={turn.isPending}
          className="h-12 w-full max-w-xs self-center rounded-lg border border-neutral-300 text-[15px] font-bold disabled:opacity-50"
          onClick={() => mutate({ offset: data.items.length })}
        >
          더 보기
        </button>
      )}
    </main>
  );
}

/** 말로 조건을 고친다. 앞에서 말한 조건에 이어서 더한다 */
function Say({
  pending,
  unknown,
  onSay,
}: {
  pending: boolean;
  unknown: string[];
  onSay: (said: string) => void;
}) {
  const [said, setSaid] = useState("");
  return (
    <form
      className="flex max-w-xl flex-col gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (!said.trim()) return;
        onSay(said);
        setSaid("");
      }}
    >
      <label
        htmlFor="cosmetics-said"
        className="flex flex-col gap-1.5 text-sm font-semibold"
      >
        말로 찾기
      </label>
      <div className="flex gap-2">
        <input
          id="cosmetics-said"
          value={said}
          maxLength={200}
          placeholder="예: 향료 빼고 히알루론산 넣어 줘"
          className="h-12 min-w-0 flex-1 rounded-lg border border-neutral-300 px-3.5"
          onChange={(event) => setSaid(event.target.value)}
        />
        <button
          type="submit"
          disabled={pending}
          className="h-12 flex-none rounded-lg bg-neutral-900 px-5 font-bold text-white disabled:bg-neutral-400"
        >
          말하기
        </button>
      </div>
      <p className={note}>
        지금은 정해 둔 말만 알아들어요. &ldquo;알코올도 빼 줘&rdquo;처럼 이어서
        말해도 돼요.
      </p>
      <div role="status" className="text-sm">
        {unknown.length > 0 && (
          <p className="break-keep">
            <b>반영하지 못했어요:</b> {unknown.join(", ")}. 성분 이름과 함께
            &ldquo;빼 줘&rdquo;나 &ldquo;넣어 줘&rdquo;라고 말해 주세요.
          </p>
        )}
      </div>
    </form>
  );
}

function Search({
  onPick,
}: {
  onPick: (op: "include" | "exclude", key: string) => void;
}) {
  const [said, setSaid] = useState("");
  const q = said.trim();
  const found = useQuery({
    queryKey: ["ingredients", q],
    enabled: q !== "",
    staleTime: Infinity,
    queryFn: async () => {
      const { data } = await api.GET("/api/cosmetics/ingredients", {
        params: { query: { q } },
      });
      if (!data) throw new Error("성분을 찾지 못했어요");
      return data;
    },
  });
  const pick = (op: "include" | "exclude", key: string) => {
    onPick(op, key);
    setSaid("");
  };

  return (
    <div className="flex max-w-xl flex-col gap-2">
      <label className="flex flex-col gap-1.5 text-sm font-semibold">
        넣거나 뺄 성분
        <input
          type="search"
          value={said}
          maxLength={100}
          placeholder="예: 히알루론산, 향료, Niacinamide"
          className="h-12 rounded-lg border border-neutral-300 px-3.5 text-base font-normal"
          onChange={(event) => setSaid(event.target.value)}
        />
      </label>
      {q !== "" && found.isError && (
        <p role="alert" className="text-sm">
          성분을 찾지 못했어요. 다시 입력해 주세요.
        </p>
      )}
      {q !== "" && found.data?.length === 0 && (
        <p role="status" className={note}>
          아는 성분 중에 없어요. 비슷한 이름으로 짐작하지 않아요.
        </p>
      )}
      {q !== "" && !!found.data?.length && (
        <ul
          aria-label="찾은 성분"
          className="divide-y divide-neutral-200 rounded-lg border border-neutral-200"
        >
          {found.data.map((term) => (
            <li
              key={term.key}
              className="flex items-center justify-between gap-3 px-3.5 py-2"
            >
              <span className="min-w-0">
                <span className="block text-[15px] font-semibold">
                  {term.name}
                </span>
                {term.ingredients.length > 1 && (
                  <span className="block truncate text-[13px] text-neutral-600">
                    {term.ingredients.length}가지: {term.ingredients.join(", ")}
                  </span>
                )}
              </span>
              <span className="flex flex-none gap-1.5">
                {(["include", "exclude"] as const).map((op) => (
                  <button
                    key={op}
                    type="button"
                    aria-label={`${term.name} ${op === "include" ? "넣기" : "빼기"}`}
                    className="h-11 rounded-lg border border-neutral-300 px-3.5 text-sm font-bold"
                    onClick={() => pick(op, term.key)}
                  >
                    {op === "include" ? "넣기" : "빼기"}
                  </button>
                ))}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** 찾은 화장품과 확인한 성분. 대화로 찾기(Chat.tsx)도 함께 쓴다 */
export function Results({
  data,
  from = "cosmetics",
}: {
  data: Recommendation;
  from?: "cosmetics" | "chat";
}) {
  return (
    <section className="flex flex-col gap-4">
      <p role="status" className="text-sm text-neutral-600">
        조건에 맞는 화장품 <b className="text-neutral-900">{data.total}</b>개
        {data.total > data.items.length && ` 중 ${data.items.length}개`}
        {data.unverified > 0 &&
          ` · 전성분을 확인하지 못해 뺀 상품 ${data.unverified}개`}
      </p>
      {data.total === 0 && (
        <p className="py-10 text-center text-lg font-bold">
          맞는 화장품이 없어요. 조건을 하나 지워 보세요
        </p>
      )}
      <ul className="grid gap-x-4 gap-y-8 sm:grid-cols-2 md:grid-cols-3">
        {data.items.map((item, i) => (
          <li key={item.product.id} className="flex min-w-0 flex-col gap-2">
            <ul>
              <ProductCard
                product={item.product}
                clicked={{ from, position: i + 1 }}
              />
            </ul>
            {item.reasons.length > 0 && (
              <ul
                aria-label="확인한 것"
                className="flex flex-col gap-1 text-sm"
              >
                {item.reasons.map((reason) => (
                  <li key={reason} className="break-keep">
                    {reason}
                  </li>
                ))}
              </ul>
            )}
            {item.research.map((research) => (
              <Research key={research.name} research={research} />
            ))}
            <details className="text-[13px] text-neutral-600">
              <summary className="cursor-pointer py-3 font-semibold">
                전성분 {item.ingredients.length}가지
              </summary>
              <p className="leading-relaxed break-keep">
                {item.ingredients
                  .map(
                    (i) =>
                      `${i.name ?? i.raw_name}${i.may_contain ? "(들어 있을 수 있음)" : ""}`,
                  )
                  .join(", ")}
              </p>
            </details>
            <p className="text-[13px] text-neutral-600">
              출처:{" "}
              {item.source.url ? (
                <a
                  href={item.source.url}
                  target="_blank"
                  rel="noopener"
                  className="underline"
                >
                  {item.source.label}
                </a>
              ) : (
                item.source.label
              )}
              {item.source.license && item.source.license_url && (
                <>
                  {" "}
                  ·{" "}
                  <a
                    href={item.source.license_url}
                    target="_blank"
                    rel="noopener"
                    className="underline"
                  >
                    {item.source.license}
                  </a>
                </>
              )}
            </p>
          </li>
        ))}
      </ul>
    </section>
  );
}

type Research = Recommendation["items"][number]["research"][number];

/** 추천 이유에 나온 성분의 연구. 차이가 없었던 연구가 있으면 접어 둔 채로도 보인다 */
function Research({ research }: { research: Research }) {
  const { name, note, studies } = research;
  if (!studies.length) {
    return <p className="text-[13px] break-keep text-neutral-600">{note}</p>;
  }
  const none = studies.filter((s) => s.outcome === "none").length;
  const mixed = studies.filter((s) => s.outcome === "mixed").length;
  const against = [
    none > 0 && `차이를 찾지 못한 연구 ${none}편`,
    mixed > 0 && `결과가 엇갈린 연구 ${mixed}편`,
  ].filter(Boolean);
  return (
    <details className="text-[13px] text-neutral-600">
      <summary className="cursor-pointer py-3 font-semibold break-keep">
        {name} 연구 {studies.length}편
        {against.length > 0 && ` · ${against.join(", ")}`}
      </summary>
      <p className="rounded-lg bg-neutral-100 px-3 py-2 break-keep">{note}</p>
      <ul
        aria-label={`${name} 연구`}
        className="mt-3 flex flex-col gap-4 leading-relaxed"
      >
        {studies.map((study) => (
          <li key={study.url} className="flex flex-col gap-1 break-keep">
            <b className="text-neutral-900">{study.outcome_name}</b>
            <a
              href={study.url}
              target="_blank"
              rel="noopener"
              lang="en"
              className="break-words underline"
            >
              {study.title}
            </a>
            <span>
              {study.authors}, {study.journal} {study.year}
            </span>
            <p className="text-neutral-900">{study.finding}</p>
            <p>
              농도: {study.amount ?? unstated} · 제형: {study.form ?? unstated}{" "}
              · 대상: {study.who}({study.people ?? "사람 수는 초록에 없음"}) ·
              견준 것: {study.control ?? unstated}
            </p>
            {study.cautions.map((caution) => (
              <p key={caution}>{caution}</p>
            ))}
          </li>
        ))}
      </ul>
    </details>
  );
}
