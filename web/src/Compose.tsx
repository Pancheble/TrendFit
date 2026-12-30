import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { fetchMe } from "./Account";
import {
  api,
  type ComposedOutfit,
  type Outfit,
  type Product,
} from "./api/client";
import { categoryLabels } from "./labels";
import {
  SeenPrices,
  buyable,
  outside,
  totalOf,
  unpriced,
  won,
} from "./LookCart";
import { Cover } from "./Outfits";
import { HeartButton } from "./wish";

type Request = { pinned: string[]; budget?: number; seen: string[] };

/** 같은 조건이면 같은 코디가 나온다. 상품 화면의 카드와 여기서 고른 것이 어긋나지 않는다 */
function useComposed({ pinned, budget, seen }: Request, enabled = true) {
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const composed = useQuery({
    // 로그인하면 취향이 들어가서 결과가 달라진다
    queryKey: ["composed", me.data?.id, pinned, budget, seen],
    enabled: enabled && me.data !== undefined,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const { data, error, response } = await api.POST("/api/outfits/compose", {
        body: { pinned, budget, seen },
      });
      if (data) return { looks: data, reason: "" };
      const detail = error?.detail;
      // 409는 고장이 아니라 맞는 코디가 없다는 답이다
      if (response.status === 409 && typeof detail === "string")
        return { looks: [], reason: detail };
      throw new Error("코디를 만들지 못했어요");
    },
  });
  return { me, composed };
}

const path = (product: string, look = 0) =>
  `/outfits/make?pin=${product}${look ? `&look=${look}` : ""}`;

/** 상품 상세의 '이 상품으로 만든 코디'. 만들 수 없으면 아무것도 보이지 않는다 */
export function MadeWith({ product }: { product: Product }) {
  const { category } = product.attributes;
  // 스킨케어와 헤어케어는 코디의 부위가 아니다
  const { composed } = useComposed(
    { pinned: [product.id], seen: [] },
    category !== "skincare" && category !== "haircare",
  );
  const looks = composed.data?.looks.slice(0, 4) ?? [];
  if (looks.length === 0) return null;
  return (
    <section className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-xl font-bold md:text-2xl">이 상품으로 만든 코디</h2>
        <Link
          to={path(product.id)}
          className="flex min-h-11 flex-none items-center text-sm text-neutral-600"
        >
          직접 고르기 ›
        </Link>
      </div>
      <ul className="grid grid-cols-2 gap-x-0.5 gap-y-5.5 md:grid-cols-4 md:gap-y-7">
        {looks.map((look, i) => (
          <li key={look.items.map((item) => item.id).join()}>
            <Link
              to={path(product.id, i)}
              aria-label={`${look.items.map((item) => item.name).join(", ")} 코디 보기`}
              className="block hover:opacity-80"
            >
              <Cover outfit={look} />
              <p className="pt-2 text-sm font-semibold break-keep tabular-nums">
                {totalOf(look.items, look.total)}
                {unpriced(look.items)}
              </p>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export const budgets = [100_000, 200_000, 300_000, 500_000];

/** 고정한 상품은 두고 나머지를 다시 고르는 화면. 시안이 없어 최소로 만들었다 */
export function MakeOutfit() {
  const [params, setParams] = useSearchParams();
  // 고정한 것, 예산, 본 상품은 함께 바뀌어야 한다. 따로 두면 섞인 조건으로 한 번 더 묻는다
  const [request, setRequest] = useState<Request>({
    pinned: params.getAll("pin"),
    budget: budgets.find((b) => b === Number(params.get("budget"))),
    seen: [],
  });
  const [index, setIndex] = useState(Number(params.get("look")) || 0);
  // 다음에 다시 고를 때 남길 상품. 누르기 전에는 지금 코디가 바뀌지 않는다
  const [kept, setKept] = useState(request.pinned);
  const { me, composed } = useComposed(request);
  const looks = composed.data?.looks ?? [];
  const look = looks[index] ?? looks[0];
  const others = looks.filter((other) => other !== look);
  const trendy = looks.some(({ items }) => items.some((item) => item.trend));
  const waiting = composed.isPlaceholderData;

  function ask(changes: Partial<Request>) {
    const next = { ...request, pinned: kept, ...changes };
    setRequest(next);
    setIndex(0);
    // 상품을 보고 돌아와도 고정한 것과 예산이 남게 주소에도 적는다
    const query = new URLSearchParams(next.pinned.map((id) => ["pin", id]));
    if (next.budget) query.set("budget", String(next.budget));
    setParams(query, { replace: true });
  }

  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 py-5 md:py-8">
      <Link to="/outfits" className="self-start py-2 text-[15px] font-bold">
        ‹ 목록으로
      </Link>
      <div className="flex flex-col gap-1.5">
        <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
          코디 만들기
        </h1>
        <p className="text-[15px] break-keep text-neutral-600">
          마음에 드는 상품을 고정하면 나머지를 다시 골라 드려요.{" "}
          {me.data
            ? `내 취향과 ${trendy ? "유행, 인기" : "인기"}, 색을 보고 골라요.`
            : `${trendy ? "유행과 인기, 색을" : "인기와 색을"} 보고 골라요. 로그인하면 내 취향도 봐요.`}
        </p>
      </div>
      <label className="flex items-center gap-3 self-start text-sm font-semibold">
        예산
        <select
          className="h-11 rounded-lg border border-neutral-300 bg-white px-3 font-normal"
          value={request.budget ?? ""}
          onChange={(event) =>
            ask({ budget: Number(event.target.value) || undefined })
          }
        >
          <option value="">제한 없음</option>
          {budgets.map((b) => (
            <option key={b} value={b}>
              {won(b)}까지
            </option>
          ))}
        </select>
      </label>

      {composed.isPending && <p role="status">코디를 만드는 중이에요</p>}
      {composed.isError && <p role="alert">코디를 만들지 못했어요.</p>}
      {composed.data?.reason && (
        <p role="alert" className="font-semibold">
          {composed.data.reason}
        </p>
      )}

      {look && (
        <Made
          look={look}
          kept={kept}
          waiting={waiting}
          onKeep={(id) =>
            setKept(
              kept.includes(id) ? kept.filter((k) => k !== id) : [...kept, id],
            )
          }
          onAgain={() => {
            const passed = look.items.filter((item) => !kept.includes(item.id));
            // 서버가 받는 수만큼, 최근에 본 것부터 남긴다
            const seen = [...request.seen, ...passed.map((item) => item.id)];
            ask({ seen: seen.slice(-500) });
          }}
        />
      )}
      {others.length > 0 && (
        <section className="flex flex-col gap-4">
          <h2 className="text-xl font-bold">다른 코디</h2>
          <ul className="flex gap-2 overflow-x-auto p-0.5 [scrollbar-width:none]">
            {others.map((other) => (
              <li
                key={other.items.map((item) => item.id).join()}
                className="w-18 flex-none"
              >
                <button
                  type="button"
                  aria-label={`${other.items.map((item) => item.name).join(", ")} 코디 보기`}
                  className="block w-full hover:opacity-80"
                  onClick={() => {
                    setIndex(looks.indexOf(other));
                    // 이 코디에 없는 상품을 고정한 채로 두지 않는다
                    setKept(request.pinned);
                  }}
                >
                  <Cover outfit={other} />
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}

function Made({
  look,
  kept,
  waiting,
  onKeep,
  onAgain,
}: {
  look: ComposedOutfit;
  kept: string[];
  waiting: boolean;
  onKeep: (id: string) => void;
  onAgain: () => void;
}) {
  const all = look.items.every((item) => kept.includes(item.id));
  return (
    <div className="grid items-start gap-5 md:grid-cols-[5fr_7fr] md:gap-10">
      <Cover outfit={look} />
      <div className="flex min-w-0 flex-col gap-4">
        <p className="text-[15px] text-neutral-600 tabular-nums">
          총액 <strong>{totalOf(look.items, look.total)}</strong>
          {unpriced(look.items)}
          {look.available_total < look.total &&
            ` · ${buyable(look.items, look.available_total)}`}
        </p>
        <SeenPrices items={look.items} />
        <ul className="flex flex-col gap-4">
          {look.items.map((product) => {
            const on = kept.includes(product.id);
            return (
              <PinItem
                key={product.id}
                product={product}
                on={on}
                onKeep={() => onKeep(product.id)}
              >
                {product.trend && (
                  <p className="text-xs break-keep text-neutral-600">
                    요즘 유행: {product.trend}
                  </p>
                )}
              </PinItem>
            );
          })}
        </ul>
        <button
          type="button"
          className="h-14 rounded-lg bg-neutral-900 text-base font-bold text-white disabled:bg-neutral-300"
          disabled={all || waiting}
          onClick={onAgain}
        >
          {all ? "모두 고정했어요" : "나머지 다시 추천"}
        </button>
        <p role="status" className="min-h-5 text-sm">
          {waiting && "다시 고르는 중이에요"}
        </p>
      </div>
    </div>
  );
}

/** 코디의 상품 한 줄과 고정 단추. 대화로 고치는 화면도 쓴다 */
export function PinItem({
  product,
  on,
  disabled,
  onKeep,
  children,
}: {
  product: Outfit["items"][number];
  on: boolean;
  disabled?: boolean;
  onKeep: () => void;
  children?: ReactNode;
}) {
  return (
    <li aria-label={product.name} className="flex items-center gap-3">
      <img
        src={product.image_url ?? undefined}
        alt=""
        className="size-20 flex-none rounded-md bg-[#e6e9ee] object-cover"
      />
      <div className="flex min-w-0 flex-1 flex-col items-start gap-1">
        <p className="text-[13px] font-bold">
          {categoryLabels[product.attributes.category]}
          {product.brand && ` · ${product.brand}`}
        </p>
        <Link
          to={`/products/${product.id}`}
          state={{ from: "outfit" }}
          className="max-w-full truncate text-sm text-neutral-700"
        >
          {product.name}
        </Link>
        <p className="font-bold tabular-nums">
          {won(product.price)}
          {product.stock === 0 && product.price !== null && (
            <span className="ml-2 text-xs text-neutral-600">
              {outside(product) ? "판매처에서 구매" : "품절"}
            </span>
          )}
        </p>
        {children}
      </div>
      <HeartButton
        id={product.id}
        name={product.name}
        className="size-11 flex-none"
      />
      <button
        type="button"
        aria-label={`${product.name} 고정`}
        aria-pressed={on}
        className="h-11 flex-none rounded-full border border-neutral-300 px-4 text-sm aria-pressed:border-neutral-900 aria-pressed:bg-neutral-900 aria-pressed:font-bold aria-pressed:text-white"
        disabled={disabled}
        onClick={onKeep}
      >
        고정
      </button>
    </li>
  );
}
