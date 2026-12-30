import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { fetchMe } from "./Account";
import {
  api,
  type LooserOption,
  type Outfit,
  type OutfitTalk,
} from "./api/client";
import { budgets, PinItem } from "./Compose";
import { buyable, totalOf, unpriced, won } from "./LookCart";
import { Cover, useOutfit } from "./Outfits";
import { reason } from "./TryOn";

/** 한 때의 코디. 되돌리면 상품, 고정, 예산이 함께 돌아간다 */
type Step = Pick<
  OutfitTalk,
  "items" | "pinned" | "budget" | "changed" | "total" | "available_total"
> & {
  /** 저장할 때 쓰는 번호. 같은 코디를 두 번 보내도 하나만 생긴다 */
  saveId: string;
};
type Said = { said: string } | { option: LooserOption };

/** 저장한 코디를 말로 고치는 화면. 시안과 대조하지 못해 최소로 만들었다 */
export function TalkOutfit() {
  const { id = "" } = useParams();
  const { outfit, isPending, isError } = useOutfit(id);
  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 py-5 md:py-8">
      <Link
        to={`/outfits/${id}`}
        className="self-start py-2 text-[15px] font-bold"
      >
        ‹ 코디로
      </Link>
      <div className="flex flex-col gap-1.5">
        <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
          말로 코디 고치기
        </h1>
        <p className="text-[15px] break-keep text-neutral-600">
          말한 칸만 바꾸고 나머지는 그대로 둬요. 고정한 상품은 바꾸지 않아요.
        </p>
      </div>
      {isPending && <p role="status">불러오는 중이에요</p>}
      {isError && <p role="alert">코디를 불러오지 못했어요.</p>}
      {!isPending && !isError && !outfit && <p>없는 코디예요.</p>}
      {outfit && <Room key={outfit.id} outfit={outfit} />}
    </main>
  );
}

function Room({ outfit }: { outfit: Outfit }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const [steps, setSteps] = useState<Step[]>(() => [
    {
      items: outfit.items,
      pinned: [],
      budget: null,
      changed: [],
      total: outfit.total,
      available_total: outfit.available_total,
      saveId: crypto.randomUUID(),
    },
  ]);
  // 최근 것이 맨 위다. 길어져도 방금 한 답이 가려지지 않는다
  const [log, setLog] = useState<{ said: string; reply: string }[]>([]);
  const [options, setOptions] = useState<LooserOption[]>([]);
  // 한 번이라도 보여 준 상품. 다시 바꿀 때 되도록 뺀다
  const [shown, setShown] = useState(() => outfit.items.map((item) => item.id));
  const [message, setMessage] = useState("");
  const now = steps[steps.length - 1]!;

  function next(changes: Partial<Step>) {
    setSteps([...steps, { ...now, ...changes, saveId: crypto.randomUUID() }]);
    // 앞의 물음은 앞의 코디에 대한 것이다
    setOptions([]);
    setMessage("");
  }

  const talk = useMutation({
    mutationFn: async (to: Said) => {
      const items = now.items.map((item) => item.id);
      const option = "option" in to ? to.option : undefined;
      const { data, error } = await api.POST("/api/outfits/{outfit_id}/talk", {
        params: { path: { outfit_id: outfit.id } },
        body: {
          items,
          said: "said" in to ? to.said : "",
          wants: option?.wants ?? [],
          pinned: option?.pinned ?? now.pinned,
          budget: option ? option.budget : now.budget,
          // 서버가 받는 수만큼, 최근에 본 것부터 남긴다
          seen: shown.filter((id) => !items.includes(id)).slice(-500),
        },
      });
      if (!data) throw reason(error, "코디를 고치지 못했어요");
      return data;
    },
    onSuccess: ({ reply, options, ...made }, to) => {
      const same =
        made.budget === now.budget &&
        made.pinned.length === now.pinned.length &&
        made.pinned.every((id) => now.pinned.includes(id)) &&
        made.items.every((item, i) => item.id === now.items[i]?.id);
      if (!same) next(made);
      setMessage("");
      setShown([...shown, ...made.items.map((item) => item.id)]);
      setOptions(options);
      const said = "option" in to ? to.option.label : to.said;
      setLog([{ said, reply }, ...log]);
    },
  });

  const save = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST("/api/outfits/{outfit_id}/edits", {
        params: { path: { outfit_id: outfit.id } },
        body: { id: now.saveId, items: now.items.map((item) => item.id) },
      });
      if (!data) throw reason(error, "코디를 저장하지 못했어요");
      return data;
    },
    onSuccess: (saved) => {
      void client.invalidateQueries({ queryKey: ["saved-outfits"] });
      client.setQueryData(["outfits", saved.id], saved);
      navigate(`/outfits/${saved.id}`);
    },
  });

  const busy = talk.isPending || save.isPending;
  const before = new Map(now.changed.map((c) => [c.after, c.before]));
  return (
    <div className="grid items-start gap-6 md:grid-cols-[5fr_7fr] md:gap-10">
      <div className="flex min-w-0 flex-col gap-5">
        <Say busy={busy} onSay={(said) => talk.mutate({ said })} />
        {log.length > 0 && (
          <ol
            role="log"
            aria-label="대화"
            className="flex max-h-96 flex-col gap-3 overflow-y-auto text-[15px]"
          >
            {log.map(({ said, reply }, i) => (
              <li key={log.length - i} className="flex flex-col gap-1.5">
                <p className="max-w-[85%] self-end rounded-xl bg-neutral-900 px-3.5 py-2.5 break-keep text-white">
                  {said}
                </p>
                <p className="max-w-[85%] self-start rounded-xl bg-neutral-100 px-3.5 py-2.5 break-keep">
                  {reply}
                </p>
              </li>
            ))}
          </ol>
        )}
        {options.length > 0 && (
          <div
            role="group"
            aria-label="조건 풀기"
            className="flex flex-wrap gap-2"
          >
            {options.map((option) => (
              <button
                key={option.label}
                type="button"
                className="min-h-11 rounded-full border border-neutral-900 px-4 text-sm font-bold disabled:text-neutral-400"
                disabled={busy}
                onClick={() => talk.mutate({ option })}
              >
                {option.label}
              </button>
            ))}
            <button
              type="button"
              className="min-h-11 rounded-full border border-neutral-300 px-4 text-sm disabled:text-neutral-400"
              disabled={busy}
              onClick={() => setOptions([])}
            >
              그대로 둘게요
            </button>
          </div>
        )}
        {talk.isPending && <p role="status">고치는 중이에요</p>}
        {talk.isError && <p role="alert">{talk.error.message}</p>}
      </div>

      <div className="flex min-w-0 flex-col gap-4">
        <div className="w-40 md:w-52">
          <Cover outfit={now} />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-[15px] text-neutral-600 tabular-nums">
            총액 <strong>{totalOf(now.items, now.total)}</strong>
            {unpriced(now.items)}
            {now.available_total < now.total &&
              ` · ${buyable(now.items, now.available_total)}`}
          </p>
          <label className="flex items-center gap-3 text-sm font-semibold">
            예산
            <select
              className="h-11 rounded-lg border border-neutral-300 bg-white px-3 font-normal"
              value={now.budget ?? ""}
              disabled={busy}
              onChange={(event) =>
                next({ budget: Number(event.target.value) || null })
              }
            >
              <option value="">제한 없음</option>
              {[...new Set([...budgets, ...(now.budget ? [now.budget] : [])])]
                .sort((a, b) => a - b)
                .map((b) => (
                  <option key={b} value={b}>
                    {won(b)}까지
                  </option>
                ))}
            </select>
          </label>
        </div>
        {now.budget && now.total > now.budget && (
          <p className="text-sm break-keep">
            지금 총액이 예산보다 많아요. 바꿀 칸을 말하면 예산 안에서 골라요.
          </p>
        )}
        <ul className="flex flex-col gap-4">
          {now.items.map((product) => {
            const on = now.pinned.includes(product.id);
            const old = before.get(product.id);
            return (
              <PinItem
                key={product.id}
                product={product}
                on={on}
                disabled={busy}
                onKeep={() =>
                  next({
                    pinned: on
                      ? now.pinned.filter((id) => id !== product.id)
                      : [...now.pinned, product.id],
                  })
                }
              >
                {old && (
                  <p className="text-[13px] break-keep text-[#c81e5b]">
                    <b>바뀌었어요</b> · 전: {old.name}
                  </p>
                )}
              </PinItem>
            );
          })}
        </ul>
        <div className="flex gap-2">
          <button
            type="button"
            className="h-14 flex-none rounded-lg border border-neutral-900 px-5 font-bold disabled:border-neutral-300 disabled:text-neutral-400"
            disabled={busy || steps.length === 1}
            onClick={() => {
              setSteps(steps.slice(0, -1));
              setOptions([]);
              setMessage("방금 한 것을 되돌렸어요");
            }}
          >
            되돌리기
          </button>
          <button
            type="button"
            className="h-14 flex-1 rounded-lg bg-neutral-900 text-base font-bold text-white disabled:bg-neutral-300"
            disabled={busy || now.changed.length === 0}
            onClick={() => {
              if (me.data === null)
                return setMessage(
                  "로그인하면 저장할 수 있어요. 위의 로그인을 눌러 주세요",
                );
              setMessage("");
              save.mutate();
            }}
          >
            이 코디로 저장
          </button>
        </div>
        <p role="status" className="min-h-5 text-sm text-[#c81e5b]">
          {message || save.error?.message}
        </p>
        <p className="text-sm break-keep text-neutral-600">
          저장하면 원래 코디는 그대로 두고 새 코디가 생겨요. 거기서 입어 보거나
          한 번에 담을 수 있어요. 바꾼 칸은 취향으로 기억해요.
        </p>
      </div>
    </div>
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
      <label htmlFor="outfit-said" className="text-sm font-semibold">
        어떻게 고칠까요
      </label>
      <div className="flex gap-2">
        <input
          id="outfit-said"
          value={said}
          maxLength={200}
          placeholder="예: 재킷은 그대로, 청바지 대신 치마로"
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
      <p className="text-sm break-keep text-neutral-600">
        지금은 정해 둔 말만 알아들어요. 칸이나 옷 이름에 &ldquo;그대로&rdquo;,
        &ldquo;치마로&rdquo;, &ldquo;바꿔 줘&rdquo;를 붙여 말해 주세요. 모르는
        말이 섞이면 아무것도 바꾸지 않아요.
      </p>
    </form>
  );
}
