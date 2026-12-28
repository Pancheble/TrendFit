// 대화로 상품 찾기. 조건은 화면이 들고 있다가 한 말과 함께 보내고, 서버가 고친 것을 받는다
import { useMutation } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { api, type Chat as Answer, type Conditions } from "./api/client";
import { counts, outlineButton, ProductCard } from "./ProductList";
import {
  choiceNames,
  choices,
  ConditionChips,
  LONGEST,
  nothing,
  settle,
} from "./Search";

const REMEMBERED = 30; // 화면에 남기는 대화의 수. 서버에는 보내지 않는다
const note = "text-sm break-keep text-neutral-600";

const groups: [Answer["options"][number]["group"], string][] = [
  ["type", "종류"],
  ["color", "색"],
  ["price", "가격"],
];

/** 말하거나, 고친 조건으로 찾거나, 다음 상품을 부른다 */
type Turn = { said?: string; conditions?: Conditions; offset?: number };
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
  const won = (amount: number) => `${amount.toLocaleString("ko-KR")}원`;
  if (min_price !== null) found.price!.push(`${won(min_price)} 이상`);
  if (max_price !== null) found.price!.push(`${won(max_price)} 이하`);
  if (text) found.text!.push(text);
  return found;
}

/** 서버가 실제로 고친 것만 말한다. 앞뒤의 조건을 견줘서 적는다 */
function explain(before: Conditions, answer: Answer): string[] {
  const { failed, unused, products, options } = answer;
  if (failed) return ["말을 읽지 못해서 조건을 그대로 두었어요."];
  const reply: string[] = [];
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

  if (!products) reply.push("어떤 상품을 찾을까요?");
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
  const [sample, setSample] = useState(true);
  // 최근 것이 맨 위다. 길어져도 방금 한 답이 가려지지 않는다
  const [log, setLog] = useState<Line[]>([]);
  const latest = useRef(nothing);
  const turn = useMutation({
    // 한 번에 하나씩 보낸다. 앞의 답을 받은 조건에 이어서 고친다
    scope: { id: "chat" },
    mutationFn: async ({ said = "", conditions, offset = 0 }: Turn) => {
      const { data } = await api.POST("/api/agent/chat", {
        body: { said, conditions: conditions ?? latest.current, offset },
      });
      if (!data) throw new Error("지금은 찾을 수 없어요. 조건은 그대로예요.");
      return data;
    },
    onSuccess: (next, { said, offset }) => {
      const before = latest.current;
      latest.current = next.conditions as Conditions;
      if (offset) {
        setAnswer((shown) =>
          shown?.products && next.products
            ? {
                ...shown,
                products: {
                  ...next.products,
                  items: [...shown.products.items, ...next.products.items],
                },
              }
            : next,
        );
        return;
      }
      setAnswer(next);
      if (said && !next.failed) setSample(next.sample);
      setLog((lines) =>
        [
          { id: (lines[0]?.id ?? 0) + 1, said, reply: explain(before, next) },
          ...lines,
        ].slice(0, REMEMBERED),
      );
    },
  });
  const { mutate, isPending } = turn;
  const conditions = (answer?.conditions ?? nothing) as Conditions;
  const old = worded(conditions);
  const products = answer?.products;
  const any = Object.values(old).some((values) => values.length);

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
          앞에서 말한 조건을 기억하고, 바뀐 것만 고쳐서 찾아요. 주문이나 회원
          정보는 다루지 않아요.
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
          <Say busy={isPending} onSay={(said) => mutate({ said })} />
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
                  className="min-h-11 rounded-full border border-neutral-900 px-4 py-2 text-left text-sm font-bold break-keep disabled:text-neutral-400"
                  disabled={isPending}
                  onClick={() =>
                    mutate({ conditions: option.conditions as Conditions })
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

        <div className="flex min-w-0 flex-col gap-4">
          {any && (
            <section aria-label="기억한 조건" className="flex flex-col gap-2">
              <h2 className="text-[15px] font-bold">기억한 조건</h2>
              <ConditionChips
                key={JSON.stringify(conditions)}
                conditions={conditions}
                edit={(change) =>
                  mutate({ conditions: settle(latest.current, change) })
                }
              />
              <p className={note}>
                카테고리, 종류, 색, 가격은 꼭 지키고 나머지는 잘 맞을수록 앞에
                보여줘요.
              </p>
            </section>
          )}
          {!!products?.items.length && (
            <ul
              aria-label="찾은 상품"
              className="grid grid-cols-2 gap-x-3 gap-y-7 lg:grid-cols-3"
            >
              {products.items.map((product) => (
                <ProductCard key={product.id} product={product} />
              ))}
            </ul>
          )}
          {products && products.items.length < products.total && (
            <button
              type="button"
              className={`${outlineButton} self-center`}
              disabled={isPending}
              onClick={() => mutate({ offset: products.items.length })}
            >
              더 보기
            </button>
          )}
        </div>
      </div>
    </main>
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
        &ldquo;가격 제한은 없애 줘&rdquo;처럼 이어서 말해도 돼요.
      </p>
    </form>
  );
}
