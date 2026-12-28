// 대화로 상품을 찾고 코디 부르기. 조건은 화면이 들고 있다가 한 말과 함께 보내고, 서버가 고친 것을 받는다
import { useMutation } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link } from "react-router";
import {
  api,
  type Chat as Answer,
  type ComposedOutfit,
  type Conditions,
} from "./api/client";
import { budgets, PinItem } from "./Compose";
import { unpriced, won } from "./LookCart";
import { Cover } from "./Outfits";
import { counts, outlineButton, ProductCard } from "./ProductList";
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
// 코디의 부위가 아닌 상품에는 맞출 수 없다
const notWorn = ["hat", "skincare", "haircare"];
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

/** 말하거나, 고친 조건으로 찾거나, 다음 상품을 부르거나, 고른 상품으로 코디를 부른다 */
type Turn = {
  said?: string;
  conditions?: Conditions;
  outfit?: OutfitConditions;
  tool?: Answer["tool"];
  offset?: number;
  shown?: string[]; // 말할 때 화면에 있던 상품. "이 바지"를 여기서 찾는다
  pick?: string;
};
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
    return "어느 상품인지 분명하지 않아요. 상품을 찾아 '이 상품으로 코디'를 눌러 주세요.";
  if (composed!.looks.length)
    return `코디 ${composed!.looks.length}벌을 만들었어요.`;
  return `${composed!.reason}. ${
    composed!.options.length
      ? "어떤 조건을 풀까요?"
      : "조건 하나만 풀어서는 코디가 나오지 않아요. 조건을 둘 이상 지워 보세요."
  }`;
}

/** 서버가 실제로 고친 것만 말한다. 앞뒤의 조건을 견줘서 적는다 */
function explain(
  before: Conditions,
  answer: Answer,
  last: Answer | undefined,
): string[] {
  const { failed, unused, products, options } = answer;
  if (failed) return ["말을 읽지 못해서 조건을 그대로 두었어요."];
  const reply = outfitChanges(last, answer);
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
  if (again)
    reply.push("그것만 빼고 찾지는 못해서, 지운 것도 다시 나올 수 있어요.");
  if (unused.length)
    reply.push(
      `조건으로 쓰지 못했어요: ${unused.map((one) => `'${one}'`).join(", ")}`,
    );
  if (!reply.length) reply.push("바뀐 조건이 없어요.");

  if (answer.composed) reply.push(outfitResult(answer));
  else if (!products) reply.push("어떤 상품을 찾을까요?");
  else if (products.total)
    reply.push(
      `${products.capped ? "맞는 상품이 많아 앞쪽만 보여줘요. " : ""}${counts(products)}`,
    );
  else if (options.length)
    reply.push("맞는 상품이 없어요. 어떤 조건을 풀까요?");
  else
    reply.push(
      "맞는 상품이 없어요. 조건 하나만 풀어서는 나오지 않아요. 조건을 둘 이상 지워 보세요.",
    );
  if (products?.loose && products.total)
    reply.push(
      `'${answer.conditions.text}'에 꼭 맞는 상품은 없어서 나머지 조건으로 찾았어요.`,
    );
  return reply;
}

export function Chat() {
  const [answer, setAnswer] = useState<Answer>();
  // 상품과 코디를 오가도 다른 쪽에서 보던 것이 남는다
  const [products, setProducts] = useState<Answer["products"]>(null);
  const [looks, setLooks] = useState<ComposedOutfit[]>([]);
  const [index, setIndex] = useState(0);
  const [view, setView] = useState<Answer["tool"]>("products");
  const [sample, setSample] = useState(true);
  // 최근 것이 맨 위다. 길어져도 방금 한 답이 가려지지 않는다
  const [log, setLog] = useState<Line[]>([]);
  const latest = useRef<{
    conditions: Conditions;
    outfit: OutfitConditions;
    tool: Answer["tool"];
    answer?: Answer;
  }>({
    conditions: nothing,
    outfit: { pinned: [], budget: null },
    tool: "products",
  });
  const results = useRef<HTMLDivElement>(null);
  const turn = useMutation({
    // 한 번에 하나씩 보낸다. 앞의 답을 받은 조건에 이어서 고친다
    scope: { id: "chat" },
    mutationFn: async ({
      said = "",
      offset = 0,
      shown = [],
      pick,
      ...edited
    }: Turn) => {
      const { conditions, outfit, tool } = { ...latest.current, ...edited };
      const { data } = await api.POST("/api/agent/chat", {
        body: { said, conditions, outfit, tool, offset, shown, pick },
      });
      if (!data) throw new Error("지금은 찾을 수 없어요. 조건은 그대로예요.");
      return data;
    },
    onSuccess: (next, { said, offset, pick }) => {
      const { conditions: before, answer: last } = latest.current;
      latest.current = {
        conditions: next.conditions as Conditions,
        outfit: next.outfit,
        tool: next.tool,
        answer: next,
      };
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
      // 어느 상품인지 물을 때는 보던 것을 그대로 둔다. 거기서 골라야 한다
      if (!next.composed) {
        setProducts(next.products);
        setView("products");
      } else if (!next.composed.unclear) {
        setLooks(next.composed.looks);
        setIndex(0);
        setView("outfit");
        // 긴 상품 목록의 아래에서 눌러도 코디가 보이게
        if (pick) results.current?.scrollIntoView?.();
      }
      if (said && !next.failed) setSample(next.sample);
      setLog((lines) =>
        [
          {
            id: (lines[0]?.id ?? 0) + 1,
            said,
            reply: explain(before, next, last),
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
  const look = view === "outfit" ? looks[index] : undefined;
  const shown = (view === "outfit" ? look : products)?.items ?? [];
  const looser = answer?.composed?.options ?? [];
  const edit = (outfit: Partial<OutfitConditions>, tool?: Answer["tool"]) =>
    mutate({
      outfit: { ...latest.current.outfit, ...outfit },
      ...(tool && { tool }),
    });
  const unpin = (id: string) =>
    edit({ pinned: latest.current.outfit.pinned.filter((one) => one !== id) });

  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 py-5 md:gap-8 md:py-8">
      <div className="flex flex-col gap-1.5">
        <h1 className="flex flex-wrap items-center gap-2 text-2xl font-extrabold tracking-tight md:text-[32px]">
          AI 추천
          {sample && (
            <span className="rounded bg-neutral-100 px-1.5 py-1 text-[11px] leading-none font-semibold tracking-normal text-neutral-600">
              예시
            </span>
          )}
        </h1>
        <p className={note}>
          앞에서 말한 조건을 기억하고, 바뀐 것만 고쳐서 찾아요. 찾은 상품에
          어울리는 코디도 불러요. 주문이나 회원 정보는 다루지 않아요.
        </p>
        {sample && (
          <p className={note}>
            아직 AI가 아니라 정해 둔 낱말과 가격만 읽는 예시예요. 틀리면 칩을
            고쳐 주세요.
          </p>
        )}
      </div>

      <div className="grid items-start gap-6 md:grid-cols-[5fr_7fr] md:gap-10">
        <div className="flex min-w-0 flex-col gap-5">
          <Say
            busy={isPending}
            onSay={(said) =>
              mutate({
                said,
                shown: shown.slice(0, SHOWN).map((product) => product.id),
              })
            }
          />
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
                  {old[
                    option.group === "color" ? "colors" : option.group
                  ]?.join(", ")}
                  ) 풀기 · {option.total.toLocaleString("ko-KR")}개
                </button>
              ))}
            </div>
          )}
          {log.length > 0 && (
            <ol
              role="log"
              aria-label="대화"
              className="flex max-h-96 flex-col gap-3 overflow-y-auto text-[15px] [overflow-wrap:anywhere]"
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
          )}
        </div>

        <div ref={results} className="flex min-w-0 flex-col gap-4">
          {any && (
            <section
              aria-label="상품을 찾는 조건"
              className="flex flex-col gap-2"
            >
              <h2 className="text-[15px] font-bold">상품을 찾는 조건</h2>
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
            </section>
          )}
          {(pinned.length > 0 || budget !== null) && (
            <section aria-label="코디 조건" className="flex flex-col gap-2">
              <h2 className="text-[15px] font-bold">코디를 부르는 조건</h2>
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
            </section>
          )}
          {view === "outfit" && products && (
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
          {look && (
            <Look
              look={look}
              pinned={pinned}
              budget={budget}
              busy={isPending}
              onKeep={(id) =>
                pinned.includes(id) ? unpin(id) : mutate({ pick: id })
              }
            />
          )}
          {view === "outfit" && looks.length > 1 && (
            <section className="flex flex-col gap-3">
              <h2 className="text-[15px] font-bold">다른 코디</h2>
              <ul className="flex gap-2 overflow-x-auto p-0.5 [scrollbar-width:none]">
                {looks.map(
                  (other, i) =>
                    i !== index && (
                      <li
                        key={other.items.map((item) => item.id).join()}
                        className="w-18 flex-none"
                      >
                        <button
                          type="button"
                          aria-label={`${other.items.map((item) => item.name).join(", ")} 코디 보기`}
                          className="block w-full hover:opacity-80"
                          onClick={() => setIndex(i)}
                        >
                          <Cover outfit={other} />
                        </button>
                      </li>
                    ),
                )}
              </ul>
            </section>
          )}
          {view === "products" && !!products?.items.length && (
            <ul
              aria-label="찾은 상품"
              className="grid grid-cols-2 gap-x-3 gap-y-7 lg:grid-cols-3"
            >
              {products.items.map((product, i) => (
                <ProductCard
                  key={product.id}
                  product={product}
                  clicked={{ from: "chat", position: i + 1 }}
                >
                  {!notWorn.includes(product.attributes.category) && (
                    <button
                      type="button"
                      aria-label={`${product.name} 이 상품으로 코디`}
                      className="mt-1 h-11 w-full rounded-lg border border-neutral-300 px-2 text-sm font-semibold disabled:text-neutral-400"
                      disabled={isPending}
                      onClick={() => mutate({ pick: product.id })}
                    >
                      이 상품으로 코디
                    </button>
                  )}
                </ProductCard>
              ))}
            </ul>
          )}
          {view === "products" &&
            products &&
            products.items.length < products.total && (
              <button
                type="button"
                className={`${outlineButton} self-center`}
                disabled={isPending}
                onClick={() =>
                  mutate({ offset: products.items.length, tool: "products" })
                }
              >
                더 보기
              </button>
            )}
        </div>
      </div>
    </main>
  );
}

function Look({
  look,
  pinned,
  budget,
  busy,
  onKeep,
}: {
  look: ComposedOutfit;
  pinned: string[];
  budget: number | null;
  busy: boolean;
  onKeep: (id: string) => void;
}) {
  // 코디 만들기 화면은 정해 둔 예산만 받는다
  const known = budget !== null && budgets.includes(budget);
  const query = new URLSearchParams(pinned.map((id) => ["pin", id]));
  if (known) query.set("budget", String(budget));
  return (
    <section aria-label="부른 코디" className="flex flex-col gap-4">
      <div className="w-full max-w-72 self-center">
        <Cover outfit={look} />
      </div>
      <p className="text-[15px] text-neutral-600 tabular-nums">
        총액 <strong>{won(look.total)}</strong>
        {unpriced(look.items)}
        {look.available_total < look.total &&
          ` · 품절 빼고 ${won(look.available_total)}`}
      </p>
      <ul className="flex flex-col gap-4">
        {look.items.map((product) => (
          <PinItem
            key={product.id}
            product={product}
            on={pinned.includes(product.id)}
            disabled={busy}
            onKeep={() => onKeep(product.id)}
          >
            {product.trend && (
              <p className="text-xs break-keep text-neutral-600">
                요즘 유행: {product.trend}
              </p>
            )}
          </PinItem>
        ))}
      </ul>
      <p className={note}>
        <Link
          to={`/outfits/make?${query}`}
          className="inline-flex min-h-11 items-center underline"
        >
          코디 만들기에서 나머지 다시 추천받기
        </Link>
        {budget !== null && !known && " 예산은 거기서 다시 골라 주세요."}
      </p>
    </section>
  );
}

function Say({
  busy,
  onSay,
}: {
  busy: boolean;
  onSay: (said: string) => void;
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
        &ldquo;이 바지에 어울리는 코디&rdquo;라고 말해 보세요.
      </p>
    </form>
  );
}
