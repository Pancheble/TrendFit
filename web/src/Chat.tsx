// 대화로 상품과 화장품을 찾고 코디 부르기. 조건은 화면이 들고 있다가 한 말과 함께 보내고, 서버가 고친 것을 받는다
import { useMutation, useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link } from "react-router";
import { fetchMe } from "./Account";
import {
  api,
  type Chat as Answer,
  type ComposedOutfit,
  type Conditions,
  type CosmeticConditions,
  type ProductDetail,
  type Recommendation,
} from "./api/client";
import { DetailCard, LookRows, ProductRows } from "./ChatResults";
import { budgets } from "./Compose";
import { Results } from "./Cosmetics";
import { cosmeticLabels, skinTypeLabels } from "./labels";
import { won } from "./LookCart";
import { counts, outlineButton } from "./ProductList";
import {
  choiceNames,
  choices,
  ConditionChips,
  LONGEST,
  nothing,
  Pill,
  settle,
} from "./Search";

const REMEMBERED = 30; // 화면에 남기는 대화의 수. 서버에는 보내지 않는다
const SHOWN = 500; // 서버가 받는 수(server/app/agent/router.py)
const note = "text-sm break-keep text-neutral-600";

const choice =
  "min-h-11 max-w-full rounded-full border border-neutral-900 px-4 py-2 text-left text-sm font-bold break-keep [overflow-wrap:anywhere] disabled:text-neutral-400";

const groups: [Answer["options"][number]["group"], string][] = [
  ["type", "종류"],
  ["color", "색"],
  ["price", "가격"],
];

type OutfitConditions = Answer["outfit"];
type Pinned = Answer["pinned"];
type Shelf = NonNullable<Answer["recommended"]>;

/** 말하거나, 고친 조건으로 찾거나, 다음 상품을 부르거나, 고른 상품으로 코디를 부른다 */
type Turn = {
  said?: string;
  conditions?: Conditions;
  outfit?: OutfitConditions;
  cosmetics?: CosmeticConditions;
  tool?: Answer["tool"];
  offset?: number;
  ranked_at?: string | null; // 더 볼 때만. 앞쪽과 같은 순서로 이어 받는다
  shown?: string[]; // 말할 때 화면에 있던 상품. "이 바지"를 여기서 찾는다
  pick?: string;
};
/** 결과 자리에 보이는 것. 자세히 보기는 보던 것 위에 잠깐 얹힌다 */
type View = Exclude<Answer["tool"], "detail">;
type Line = { id: number; said?: string; reply: string[] };

/** 조건을 묶음마다 사람이 읽는 말로 적는다 */
function worded(conditions: Conditions): Record<string, string[]> {
  const found: Record<string, string[]> = { type: [], price: [], text: [] };
  for (const name of choiceNames) {
    const labels: Record<string, string> = choices[name][1];
    const group = name === "categories" || name === "kinds" ? "type" : name;
    (found[group] ??= []).push(
      ...conditions[name].map((value) => labels[value] ?? value),
    );
  }
  const { min_price, max_price, text } = conditions;
  if (min_price !== null) found.price!.push(`${won(min_price)} 이상`);
  if (max_price !== null) found.price!.push(`${won(max_price)} 이하`);
  if (text) found.text!.push(text);
  return found;
}

const nameIn = (pinned: Pinned, id: string) =>
  pinned.find((product) => product.id === id)?.name ?? "지금은 없는 상품";

/** 코디의 조건에서 바뀐 것 */
function outfitChanges(before: Answer | undefined, answer: Answer): string[] {
  const old = before?.outfit.pinned ?? [];
  const now = answer.outfit.pinned;
  const gone = old.filter((id) => !now.includes(id));
  const come = now.filter((id) => !old.includes(id));
  const reply: string[] = [];
  if (come.length)
    reply.push(
      `고정했어요: ${come.map((id) => nameIn(answer.pinned, id)).join(", ")}`,
    );
  if (gone.length)
    reply.push(
      `고정을 풀었어요: ${gone.map((id) => nameIn(before!.pinned, id)).join(", ")}`,
    );
  const budget = answer.outfit.budget ?? null;
  if (budget !== (before?.outfit.budget ?? null))
    reply.push(
      budget === null
        ? "코디 예산을 없앴어요."
        : `코디 예산: ${won(budget)}까지`,
    );
  return reply;
}

function outfitResult({ composed }: Answer): string {
  if (composed!.unclear)
    return "어느 상품인지 분명하지 않아요. 상품의 '이 상품으로 코디'나 '고정'을 눌러 주세요.";
  if (composed!.looks.length)
    return `코디 ${composed!.looks.length}벌을 만들었어요.`;
  return `${composed!.reason}. ${
    composed!.options.length
      ? "어떤 조건을 풀까요?"
      : "조건 하나만 풀어서는 코디가 나오지 않아요. 조건을 둘 이상 지워 보세요."
  }`;
}

/** 화장품 조건을 사람이 읽는 말로 적는다. 성분의 이름은 서버가 준다 */
function shelfWords({ conditions, terms }: Recommendation): string[] {
  const { category, skin_type, include = [] } = conditions;
  return [
    ...(category ? [cosmeticLabels[category]] : []),
    ...(skin_type ? [`${skinTypeLabels[skin_type]} 피부`] : []),
    ...terms.map(
      ({ key, name }) => `${name} ${include.includes(key) ? "넣기" : "빼기"}`,
    ),
  ];
}

function shelfResult({ found, options, empty }: Shelf): string {
  if (found.total)
    return `화장품 ${found.total.toLocaleString("ko-KR")}개를 찾았어요.`;
  if (empty) return "전성분을 확인한 화장품이 아직 없어요.";
  return options.length
    ? "맞는 화장품이 없어요. 어떤 조건을 풀까요?"
    : "맞는 화장품이 없어요. 조건 하나만 풀어서는 나오지 않아요. 조건을 둘 이상 지워 보세요.";
}

/** AI가 한 말이 있으면 먼저 보이고, 그 뒤에는 서버가 실제로 고친 것만 앞뒤의 조건을 견줘서 적는다 */
function explain(
  before: Conditions,
  answer: Answer,
  last: Answer | undefined,
  shelf: Shelf | undefined,
): string[] {
  const { failed, limited, unused, products, options, recommended } = answer;
  if (limited)
    return [
      "오늘 말할 수 있는 횟수를 다 썼어요. 조건은 그대로예요. 칩을 고치면 계속 찾을 수 있어요.",
    ];
  if (failed) return ["말을 읽지 못해서 조건을 그대로 두었어요."];
  const reply = [
    ...(answer.reply ? [answer.reply] : []),
    ...outfitChanges(last, answer),
  ];
  const old = worded(before);
  const now = worded(answer.conditions as Conditions);
  let again = false;
  for (const group of Object.keys(now)) {
    const gone = old[group]!.filter((one) => !now[group]!.includes(one));
    const come = now[group]!.filter((one) => !old[group]!.includes(one));
    if (gone.length && come.length)
      reply.push(`바꿨어요: ${gone.join(", ")} → ${come.join(", ")}`);
    else if (come.length) reply.push(`더했어요: ${come.join(", ")}`);
    else if (gone.length) reply.push(`지웠어요: ${gone.join(", ")}`);
    again ||=
      gone.length > 0 &&
      now[group]!.length === 0 &&
      (group === "type" || group === "colors");
  }
  if (recommended) {
    const had = shelf ? shelfWords(shelf.found) : [];
    const has = shelfWords(recommended.found);
    const come = has.filter((one) => !had.includes(one));
    const gone = had.filter((one) => !has.includes(one));
    if (come.length) reply.push(`더했어요: ${come.join(", ")}`);
    if (gone.length) reply.push(`지웠어요: ${gone.join(", ")}`);
  }
  if (again)
    reply.push("그것만 빼고 찾지는 못해서, 지운 것도 다시 나올 수 있어요.");
  if (unused.length)
    reply.push(
      `조건으로 쓰지 못했어요: ${unused.map((one) => `'${one}'`).join(", ")}`,
    );
  if (answer.tool === "detail") {
    reply.push(
      answer.detail
        ? `자세히 보여 드려요: ${answer.detail.name}`
        : "어느 상품인지 분명하지 않아요. 보려는 상품의 이름을 눌러 주세요.",
    );
    return reply;
  }
  if (!reply.length) reply.push("바뀐 조건이 없어요.");

  if (recommended) reply.push(shelfResult(recommended));
  else if (answer.composed) reply.push(outfitResult(answer));
  else if (!products) reply.push("어떤 상품을 찾을까요?");
  else if (products.total)
    reply.push(
      `${products.capped ? "맞는 상품이 많아 앞쪽만 보여줘요. " : ""}${counts(products)}`,
    );
  else if (options.length)
    reply.push("맞는 상품이 없어요. 어떤 조건을 풀까요?");
  else if (Object.values(now).filter((values) => values.length).length === 1)
    reply.push("그런 상품이 아직 없어요. 다른 조건으로 말해 보세요.");
  else
    reply.push(
      "맞는 상품이 없어요. 조건 하나만 풀어서는 나오지 않아요. 조건을 둘 이상 지워 보세요.",
    );
  if (options.some(({ group }) => group === "price"))
    reply.push("가격 정보가 없는 상품은 가격 조건이 있으면 나오지 않아요.");
  if (products?.loose && products.total)
    reply.push(
      `'${answer.conditions.text}'에 꼭 맞는 상품은 없어서 나머지 조건으로 찾았어요.`,
    );
  return reply;
}

export function Chat() {
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const [answer, setAnswer] = useState<Answer>();
  // 상품과 코디를 오가도 다른 쪽에서 보던 것이 남는다
  const [products, setProducts] = useState<Answer["products"]>(null);
  const [looks, setLooks] = useState<ComposedOutfit[]>([]);
  const [open, setOpen] = useState(false); // 떠 있는 대화창
  const [shelf, setShelf] = useState<Shelf>();
  const [detail, setDetail] = useState<ProductDetail | null>(null);
  const [view, setView] = useState<View>("products");
  // AI가 읽는지 예시가 읽는지는 첫 답을 받아야 안다
  const [sample, setSample] = useState<boolean>();
  // 최근 것이 맨 위다. 길어져도 방금 한 답이 가려지지 않는다
  const [log, setLog] = useState<Line[]>([]);
  const latest = useRef<{
    conditions: Conditions;
    outfit: OutfitConditions;
    cosmetics: CosmeticConditions;
    tool: Answer["tool"];
    answer?: Answer;
    shelf?: Shelf;
    rankedAt?: Answer["ranked_at"]; // 보이는 상품의 순서를 정한 때
  }>({
    conditions: nothing,
    outfit: { pinned: [], budget: null },
    cosmetics: { include: [], exclude: [] },
    tool: "products",
  });
  const results = useRef<HTMLDivElement>(null);
  const turn = useMutation({
    // 한 번에 하나씩 보낸다. 앞의 답을 받은 조건에 이어서 고친다
    scope: { id: "chat" },
    mutationFn: async ({
      said = "",
      offset = 0,
      ranked_at = null,
      shown = [],
      pick,
      ...edited
    }: Turn) => {
      const { conditions, outfit, cosmetics, tool } = {
        ...latest.current,
        ...edited,
      };
      const { data } = await api.POST("/api/agent/chat", {
        body: {
          said,
          conditions,
          outfit,
          cosmetics,
          tool,
          offset,
          ranked_at,
          shown,
          pick,
        },
      });
      if (!data) throw new Error("지금은 찾을 수 없어요. 조건은 그대로예요.");
      return data;
    },
    onSuccess: (next, { said, offset, pick }) => {
      const {
        conditions: before,
        answer: last,
        shelf: had,
        tool: doing,
        rankedAt,
      } = latest.current;
      const recommended = next.recommended ?? undefined;
      latest.current = {
        conditions: next.conditions as Conditions,
        outfit: next.outfit,
        cosmetics: next.cosmetics,
        // 자세히 보기는 하던 일을 바꾸지 않는다
        tool: next.tool === "detail" ? doing : next.tool,
        answer: next,
        shelf: recommended ?? had,
        rankedAt: next.products ? next.ranked_at : rankedAt,
      };
      if (offset && recommended) {
        setShelf((shown) => ({
          ...recommended,
          found: {
            ...recommended.found,
            items: [...(shown?.found.items ?? []), ...recommended.found.items],
          },
        }));
        return;
      }
      if (offset) {
        setProducts((shown) =>
          shown && next.products
            ? {
                ...next.products,
                items: [...shown.items, ...next.products.items],
              }
            : next.products,
        );
        return;
      }
      setAnswer(next);
      setDetail(next.detail);
      // 어느 상품인지 묻거나 자세히 보거나 읽지 않았을 때는 보던 것을 그대로 둔다
      if (next.tool === "detail" || next.limited) {
        // 그대로 둔다
      } else if (recommended) {
        setShelf(recommended);
        setView("cosmetics");
      } else if (!next.composed) {
        setProducts(next.products);
        setView("products");
      } else if (!next.composed.unclear) {
        setLooks(next.composed.looks);
        setView("outfit");
      }
      // 긴 목록의 아래에서 말하거나 눌러도 답과 새 목록이 보이게
      setOpen(false);
      if (said || pick) results.current?.scrollIntoView?.();
      if (said && !next.failed && !next.limited) setSample(next.sample);
      setLog((lines) =>
        [
          {
            id: (lines[0]?.id ?? 0) + 1,
            said,
            reply: explain(before, next, last, had),
          },
          ...lines,
        ].slice(0, REMEMBERED),
      );
    },
  });
  const { mutate, isPending } = turn;
  const conditions = (answer?.conditions ?? nothing) as Conditions;
  const old = worded(conditions);
  const any = Object.values(old).some((values) => values.length);
  const { pinned = [], budget = null } = answer?.outfit ?? {};
  // 화면에 보이는 상품. "이 바지"를 여기서 찾는다
  const shown =
    view === "outfit"
      ? [...new Set(looks.flatMap((look) => look.items.map(({ id }) => id)))]
      : view === "cosmetics"
        ? (shelf?.found.items.map(({ product }) => product.id) ?? [])
        : (products?.items.map(({ id }) => id) ?? []);
  const looser = answer?.composed?.options ?? [];
  const edit = (outfit: Partial<OutfitConditions>, tool?: Answer["tool"]) =>
    mutate({
      outfit: { ...latest.current.outfit, ...outfit },
      ...(tool && { tool }),
    });
  const reshelve = (cosmetics: Partial<CosmeticConditions>) =>
    mutate({
      cosmetics: { ...latest.current.cosmetics, ...cosmetics },
      tool: "cosmetics",
    });
  const unpin = (id: string) =>
    edit({ pinned: latest.current.outfit.pinned.filter((one) => one !== id) });

  const say = (said: string) => mutate({ said, shown: shown.slice(0, SHOWN) });
  const started = log.length > 0;
  // 서버의 예시 해석기가 알아듣는 말만 권한다
  const suggestions = !started
    ? ["갈색 기모 바지", "20만 원 이하 코디 추천해 줘"]
    : view === "outfit"
      ? [budget === null ? "20만 원 이하로" : "예산은 상관없어"]
      : view === "products" && products?.items.length
        ? [
            conditions.max_price === null
              ? "3만 원 이하로"
              : "가격 제한은 없애 줘",
            conditions.colors.length ? "색은 상관없어" : "검정색만 보여 줘",
          ]
        : [];
  const suggested = suggestions.map((said) => (
    <button
      key={said}
      type="button"
      className="min-h-11 rounded-full border border-neutral-200 bg-white px-4 text-sm shadow-md disabled:text-neutral-400"
      disabled={isPending}
      onClick={() => say(said)}
    >
      {said}
    </button>
  ));

  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 pt-5 pb-48 md:pt-8">
      <div className="flex flex-col gap-1.5">
        <h1 className="flex flex-wrap items-center gap-2 text-2xl font-extrabold tracking-tight md:text-[32px]">
          AI 검색
          {sample && (
            <span className="rounded bg-neutral-100 px-1.5 py-1 text-[11px] leading-none font-semibold tracking-normal text-neutral-600">
              예시
            </span>
          )}
        </h1>
        {!started && (
          <p className={note}>
            앞에서 말한 조건을 기억하고, 바뀐 것만 고쳐서 찾아요. 찾은 상품에
            어울리는 코디도 부르고, 화장품은 성분으로 찾아요. 주문하거나 회원
            정보를 바꿀 수는 없어요. 한 말은 외부 AI가 읽을 수 있으니 개인
            정보는 적지 마세요.
            {me.data && (
              <>
                {" "}
                좋아하거나 피하는 색, 핏, 무늬 같은 취향 요약도 함께 보낼 수
                있어요. 요약에 이름이나 언제 어떤 상품을 봤는지는 넣지 않아요.
              </>
            )}
          </p>
        )}
        {sample && (
          <p className={note}>
            아직 AI가 아니라 정해 둔 낱말과 가격만 읽는 예시예요. 틀리면 칩을
            고쳐 주세요.
          </p>
        )}
      </div>

      {!started && (
        <div className="flex w-full max-w-xl flex-col gap-4">
          <Say busy={isPending} onSay={say} />
          <div className="flex flex-wrap gap-2">{suggested}</div>
        </div>
      )}

      <div ref={results} className="flex min-w-0 flex-col gap-4">
        {turn.isError && (
          <div role="alert" className="flex flex-col items-start gap-2">
            <p>{turn.error.message}</p>
            <button
              type="button"
              className={outlineButton}
              onClick={() => mutate(turn.variables)}
            >
              다시 찾기
            </button>
          </div>
        )}
        {isPending && <p role="status">찾는 중이에요</p>}
        {started && (
          <section
            aria-label="이렇게 이해했어요"
            className="flex flex-col gap-3"
          >
            <h2 className="text-[15px] font-bold">이렇게 이해했어요</h2>
            {view === "products" && any && (
              <div
                role="group"
                aria-label="상품을 찾는 조건"
                className="flex flex-col gap-2"
              >
                <ConditionChips
                  key={JSON.stringify(conditions)}
                  conditions={conditions}
                  edit={(change) =>
                    mutate({
                      conditions: settle(latest.current.conditions, change),
                      tool: "products",
                    })
                  }
                />
                <p className={note}>
                  카테고리, 종류, 색, 가격은 꼭 지키고 나머지는 잘 맞을수록 앞에
                  보여줘요.
                </p>
              </div>
            )}
            {view === "cosmetics" && shelf && (
              <ShelfChips found={shelf.found} onEdit={reshelve} />
            )}
            {(pinned.length > 0 || budget !== null) && (
              <div
                role="group"
                aria-label="코디 조건"
                className="flex flex-wrap items-center gap-2"
              >
                <h3 className="text-sm text-neutral-600">코디를 부르는 조건</h3>
                <ul className="flex flex-wrap gap-2">
                  {pinned.map((id) => {
                    const name = nameIn(answer!.pinned, id);
                    return (
                      <Pill
                        key={id}
                        name={`${name} 고정`}
                        onRemove={() => unpin(id)}
                      >
                        <span className="max-w-52 truncate pl-4">{name}</span>
                      </Pill>
                    );
                  })}
                  {budget !== null && (
                    <Pill name="예산" onRemove={() => edit({ budget: null })}>
                      <span className="pl-4">예산 {won(budget)}까지</span>
                    </Pill>
                  )}
                </ul>
              </div>
            )}
            <div
              aria-live="polite"
              className="flex flex-col gap-1 text-sm break-keep text-neutral-600"
            >
              {log[0]!.reply.map((line) => (
                <p key={line}>{line}</p>
              ))}
            </div>
          </section>
        )}
        {looser.length > 0 && (
          <div
            role="group"
            aria-label="코디 조건 풀기"
            className="flex flex-wrap gap-2"
          >
            {looser.map((option) => {
              const freed = pinned.find((id) => !option.pinned.includes(id));
              return (
                <button
                  key={freed ?? "budget"}
                  type="button"
                  className={choice}
                  disabled={isPending}
                  onClick={() => mutate({ outfit: option, tool: "outfit" })}
                >
                  {freed
                    ? `${nameIn(answer!.pinned, freed)} 고정 풀기`
                    : option.budget
                      ? `예산 ${won(option.budget)}까지 올리기`
                      : "예산 풀기"}
                </button>
              );
            })}
          </div>
        )}
        {!!answer?.options.length && (
          <div
            role="group"
            aria-label="조건 풀기"
            className="flex flex-wrap gap-2"
          >
            {answer.options.map((option) => (
              <button
                key={option.group}
                type="button"
                className={choice}
                disabled={isPending}
                onClick={() =>
                  mutate({
                    conditions: option.conditions as Conditions,
                    tool: "products",
                  })
                }
              >
                {new Map(groups).get(option.group)}(
                {old[option.group === "color" ? "colors" : option.group]?.join(
                  ", ",
                )}
                ) 풀기 · {option.total.toLocaleString("ko-KR")}개
              </button>
            ))}
          </div>
        )}
        {view === "cosmetics" && !!shelf?.options.length && (
          <div
            role="group"
            aria-label="화장품 조건 풀기"
            className="flex flex-wrap gap-2"
          >
            {shelf.options.map((option) => (
              <button
                key={option.label}
                type="button"
                className={choice}
                disabled={isPending}
                onClick={() => reshelve(option.conditions)}
              >
                {option.label} 풀기 · {option.total.toLocaleString("ko-KR")}개
              </button>
            ))}
          </div>
        )}
        {detail && (
          <DetailCard product={detail} onClose={() => setDetail(null)} />
        )}
        {view !== "products" && products && (
          <button
            type="button"
            className="self-start py-2 text-[15px] font-bold"
            onClick={() => {
              latest.current.tool = "products";
              setView("products");
            }}
          >
            ‹ 찾던 상품 보기
          </button>
        )}
        {view === "outfit" && looks.length > 0 && (
          <>
            <LookRows
              looks={looks}
              pinned={pinned}
              busy={isPending}
              onKeep={(id) =>
                pinned.includes(id) ? unpin(id) : mutate({ pick: id })
              }
            />
            <MakeLink pinned={pinned} budget={budget} />
          </>
        )}
        {view === "cosmetics" && !!shelf?.found.items.length && (
          <Results data={shelf.found} from="chat" />
        )}
        {view === "cosmetics" &&
          shelf &&
          shelf.found.items.length < shelf.found.total && (
            <button
              type="button"
              className={`${outlineButton} self-center`}
              disabled={isPending}
              onClick={() =>
                mutate({ offset: shelf.found.items.length, tool: "cosmetics" })
              }
            >
              더 보기
            </button>
          )}
        {view === "products" && !!products?.items.length && (
          <ProductRows
            products={products.items}
            conditions={conditions}
            busy={isPending}
            onPick={(id) => mutate({ pick: id })}
          />
        )}
        {view === "products" &&
          products &&
          products.items.length < products.total && (
            <button
              type="button"
              className={`${outlineButton} self-center`}
              disabled={isPending}
              onClick={() =>
                mutate({
                  offset: products.items.length,
                  ranked_at: latest.current.rankedAt,
                  tool: "products",
                })
              }
            >
              더 보기
            </button>
          )}
      </div>

      {started && (
        // 좁은 화면에서는 입어 보기 알림(TryOnStatus)보다 위에 둔다
        <div
          className="fixed right-4 bottom-20 z-20 flex max-w-[calc(100vw-2rem)] flex-col items-end gap-2 md:bottom-6"
          onKeyDown={(event) => event.key === "Escape" && setOpen(false)}
        >
          {open ? (
            <div
              role="dialog"
              aria-label="AI에게 말하기"
              className="flex max-h-[70dvh] w-96 max-w-full flex-col gap-3 rounded-2xl border border-neutral-200 bg-white p-4 shadow-xl"
            >
              <Say busy={isPending} onSay={say} autoFocus />
              <div className="flex flex-wrap gap-2">{suggested}</div>
              <ol
                role="log"
                aria-label="대화"
                className="flex min-h-0 flex-col gap-3 overflow-y-auto text-[15px] [overflow-wrap:anywhere]"
              >
                {log.map(({ id, said, reply }) => (
                  <li key={id} className="flex flex-col gap-1.5">
                    {said && (
                      <p className="max-w-[85%] self-end rounded-xl bg-neutral-900 px-3.5 py-2.5 break-keep text-white">
                        {said}
                      </p>
                    )}
                    <div className="flex max-w-[85%] flex-col gap-1 self-start rounded-xl bg-neutral-100 px-3.5 py-2.5 break-keep">
                      {reply.map((line) => (
                        <p key={line}>{line}</p>
                      ))}
                    </div>
                  </li>
                ))}
              </ol>
            </div>
          ) : (
            // 좁은 화면에서는 목록을 가려서 대화창 안에만 둔다
            <div className="hidden flex-col items-end gap-2 md:flex">
              {suggested}
            </div>
          )}
          <button
            type="button"
            aria-expanded={open}
            className="h-14 rounded-full bg-neutral-900 px-6 font-bold text-white shadow-lg"
            onClick={() => setOpen(!open)}
          >
            {open ? "대화 닫기" : "이어서 말하기"}
          </button>
        </div>
      )}
    </main>
  );
}

/** 화장품을 찾는 조건. 지우면 말하지 않고 다시 찾는다 */
function ShelfChips({
  found: { conditions, terms },
  onEdit,
}: {
  found: Recommendation;
  onEdit: (conditions: Partial<CosmeticConditions>) => void;
}) {
  const { category, skin_type, include = [], exclude = [] } = conditions;
  if (!category && !skin_type && !terms.length) return null;
  const without = (keys: string[], gone: string) =>
    keys.filter((key) => key !== gone);
  return (
    <div
      role="group"
      aria-label="화장품을 찾는 조건"
      className="flex flex-col gap-2"
    >
      <ul className="flex flex-wrap gap-2">
        {category && (
          <Pill
            name={cosmeticLabels[category]}
            onRemove={() => onEdit({ category: null })}
          >
            <span className="pl-4">{cosmeticLabels[category]}</span>
          </Pill>
        )}
        {skin_type && (
          <Pill
            name={`${skinTypeLabels[skin_type]} 피부`}
            onRemove={() => onEdit({ skin_type: null })}
          >
            <span className="pl-4">{skinTypeLabels[skin_type]} 피부</span>
          </Pill>
        )}
        {terms.map(({ key, name }) => {
          const said = `${name} ${include.includes(key) ? "넣기" : "빼기"}`;
          return (
            <Pill
              key={key}
              name={`${said} 조건`}
              onRemove={() =>
                onEdit({
                  include: without(include, key),
                  exclude: without(exclude, key),
                })
              }
            >
              <span className="pl-4">{said}</span>
            </Pill>
          );
        })}
      </ul>
      <p className={note}>
        전성분을 확인한 화장품만 보여 드려요. 효과는 말하지 않아요. 피부 타입은
        순서를 정할 때만 써요.
      </p>
    </div>
  );
}

/** 코디 만들기 화면은 정해 둔 예산만 받는다 */
function MakeLink({
  pinned,
  budget,
}: {
  pinned: string[];
  budget: number | null;
}) {
  const known = budget !== null && budgets.includes(budget);
  const query = new URLSearchParams(pinned.map((id) => ["pin", id]));
  if (known) query.set("budget", String(budget));
  return (
    <p className={note}>
      <Link
        to={`/outfits/make?${query}`}
        className="inline-flex min-h-11 items-center underline"
      >
        코디 만들기에서 나머지 다시 추천받기
      </Link>
      {budget !== null && !known && " 예산은 거기서 다시 골라 주세요."}
    </p>
  );
}

function Say({
  busy,
  onSay,
  autoFocus,
}: {
  busy: boolean;
  onSay: (said: string) => void;
  autoFocus?: boolean;
}) {
  const [said, setSaid] = useState("");
  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (!said.trim() || busy) return;
        onSay(said.trim());
        setSaid("");
      }}
    >
      <label htmlFor="chat-said" className="text-sm font-semibold">
        어떤 상품을 찾나요
      </label>
      <div className="flex gap-2">
        <input
          id="chat-said"
          value={said}
          maxLength={LONGEST}
          autoComplete="off"
          autoFocus={autoFocus}
          placeholder="예: 갈색 기모 바지"
          className="h-12 min-w-0 flex-1 rounded-lg border border-neutral-300 px-3.5"
          onChange={(event) => setSaid(event.target.value)}
        />
        <button
          type="submit"
          disabled={busy}
          className="h-12 flex-none rounded-lg bg-neutral-900 px-5 font-bold text-white disabled:bg-neutral-400"
        >
          말하기
        </button>
      </div>
      <p className={note}>
        &ldquo;3만 원 이하로&rdquo;, &ldquo;검정색으로 바꿔 줘&rdquo;,
        &ldquo;가격 제한은 없애 줘&rdquo;처럼 이어서 말해도 돼요. 상품이 나오면
        &ldquo;이 바지에 어울리는 코디&rdquo;나 &ldquo;이 바지 자세히 보여
        줘&rdquo;라고 말해 보세요.
      </p>
    </form>
  );
}
