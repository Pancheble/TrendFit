// 코디 보기와 입어 보기가 함께 쓰는 '한 번에 담기'. 사이즈를 고르고, 품절이면 먼저 묻는다
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { fetchMe } from "./Account";
import type { Cart, Outfit } from "./api/client";

/** 공급처에 가격이 없는 상품은 지어내지 않고 없다고 말한다 */
export const won = (price: number | null) =>
  price === null ? "가격 정보 없음" : `${price.toLocaleString("ko-KR")}원`;

type Priced = { price: number | null }[];
const noPrices = (items: Priced) =>
  items.length > 0 && items.every((p) => p.price === null);

/** 가격을 하나도 모르면 0원이라 하지 않는다 */
export const totalOf = (items: Priced, total: number) =>
  won(noPrices(items) ? null : total);

/** 총액에 넣지 못한 상품이 있으면 알린다 */
export function unpriced(items: Priced) {
  const count = items.filter((p) => p.price === null).length;
  return count > 0 && !noPrices(items)
    ? ` · 가격 정보 없는 상품 ${count}개 빼고`
    : "";
}

/**
 * 가격은 알지만 우리가 팔지 않는 실제 상품. 재고를 모르니 품절이라고 하지 않고,
 * 판매처로 보낸다(docs/product/commerce.md)
 */
export const outside = (p: { kind: string; price: number | null }) =>
  p.kind === "real" && p.price !== null;

/** 쇼핑몰 상품의 가격은 모을 때 본 값이다. 지금 파는 값처럼 보이지 않게 총액에 붙인다 */
export const SeenPrices = ({
  items,
}: {
  items: Parameters<typeof outside>[0][];
}) =>
  items.some(outside) ? (
    <p className="text-xs text-neutral-600">
      쇼핑몰 상품은 모을 때 본 가격이에요. 지금 파는 가격과 다를 수 있어요.
    </p>
  ) : null;

/** 총액 옆에 붙이는 말. 여기서 살 수 있는 상품만 더한 값이다 */
export const buyable = (
  items: { kind: string; price: number | null }[],
  total: number,
) =>
  `${items.some(outside) ? "여기서 살 수 없는 상품" : "품절"} 빼고 ${won(total)}`;

type Item = Outfit["items"][number];

export function useLookCart({
  items,
  storageKey,
  send,
  refresh,
  onStart,
}: {
  items: Item[];
  /** 고른 사이즈를 둘 이름. 코디나 입어 보기마다 다르게 준다 */
  storageKey: string;
  send: (body: {
    sizes: Record<string, string>;
    skip_sold_out: boolean;
  }) => Promise<{ data?: Cart; error?: unknown }>;
  /** 담지 못했을 때 다시 받을 것 */
  refresh: string;
  onStart?: () => void;
}) {
  const client = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const [, setVersion] = useState(0);
  const [message, setMessage] = useState("");
  const [asking, setAsking] = useState(false);

  // 다른 화면에 갔다 와도 남게 탭에 둔다. 사람마다 따로다
  const key = `sizes:${me.data?.id}:${storageKey}`;
  const picked: Record<string, string> = JSON.parse(
    sessionStorage.getItem(key) ?? "{}",
  );

  const canBuy = (p: Item) => p.price !== null && p.stock > 0;
  // 품절이거나 가격 정보가 없어 살 수 없는 상품
  const soldOut = items.filter((p) => !canBuy(p));
  const available = items.filter(canBuy);
  /** 사이즈가 하나뿐이면 고르지 않아도 된다. 그 사이 품절된 선택은 버린다 */
  const sizeOf = (product: Item) => {
    const only = product.sizes.length === 1 ? product.sizes[0] : undefined;
    const size = only?.size ?? picked[product.id];
    return product.sizes.find((s) => s.size === size && s.stock > 0)?.size;
  };

  const add = useMutation({
    mutationFn: async (skip: boolean) => {
      const { data, error } = await send({
        sizes: Object.fromEntries(
          available.map((p) => [p.id, sizeOf(p) ?? ""]),
        ),
        skip_sold_out: skip,
      });
      if (data) return data;
      const detail =
        error && typeof error === "object" && "detail" in error
          ? error.detail
          : undefined;
      throw new Error(
        typeof detail === "string" ? detail : "장바구니에 담지 못했어요",
      );
    },
    onSuccess: (data) => {
      setAsking(false);
      client.setQueryData(["cart", me.data?.id], data);
    },
    // 그 사이에 재고나 칸이 바뀌었을 수 있다
    onError: () => client.invalidateQueries({ queryKey: [refresh] }),
  });

  /** 담기 결과를 지우고 다른 말을 보여 준다 */
  function say(text: string) {
    add.reset();
    setMessage(text);
  }

  return {
    items,
    soldOut,
    available,
    sizeOf,
    message,
    asking,
    add,
    say,
    pick(id: string, size: string) {
      sessionStorage.setItem(key, JSON.stringify({ ...picked, [id]: size }));
      setVersion((v) => v + 1);
      say("");
    },
    submit(skip: boolean) {
      onStart?.();
      if (me.data === null)
        return say("로그인하면 담을 수 있어요. 위의 로그인을 눌러 주세요");
      const missing = available.find((p) => !sizeOf(p));
      if (missing) return say(`${missing.name}의 사이즈를 먼저 골라 주세요`);
      say("");
      if (soldOut.length > 0 && !skip) return setAsking(true);
      add.mutate(skip);
    },
  };
}

type LookCart = ReturnType<typeof useLookCart>;

export function SizeSelect({
  cart,
  product,
}: {
  cart: LookCart;
  product: Item;
}) {
  if (product.price === null) return null;
  if (outside(product))
    return <span className="text-xs text-neutral-600">판매처에서 구매</span>;
  if (product.stock === 0)
    return (
      <span className="rounded bg-neutral-100 px-1.5 py-1 text-[11px] leading-none font-semibold text-neutral-600">
        품절
      </span>
    );
  if (product.sizes.length <= 1) return null;
  return (
    <select
      aria-label={`${product.name} 사이즈`}
      className="h-11 max-w-full rounded-lg border border-neutral-300 bg-white px-2 text-sm"
      value={cart.sizeOf(product) ?? ""}
      onChange={(event) => cart.pick(product.id, event.target.value)}
    >
      <option value="">사이즈 고르기</option>
      {product.sizes.map((s) => (
        <option key={s.size} value={s.size} disabled={s.stock === 0}>
          {s.size}
          {s.stock === 0 && " · 품절"}
        </option>
      ))}
    </select>
  );
}

/** 품절 묻기, 담기 버튼, 결과. children은 묻는 칸과 버튼 사이에 둔다 */
export function AddLook({
  cart,
  label,
  availableTotal,
  disabled,
  error,
  children,
}: {
  cart: LookCart;
  label: string;
  availableTotal: number;
  disabled?: boolean;
  error?: string;
  children?: ReactNode;
}) {
  const { items, soldOut, available, add } = cart;
  const what = soldOut.some((p) => p.price === null || outside(p))
    ? "살 수 없는"
    : "품절";
  return (
    <>
      {cart.asking && soldOut.length > 0 && (
        <SoldOutBox
          label={`${what} 상품 처리`}
          title={
            what === "품절" && soldOut.length === 1
              ? `${soldOut[0]!.name} 상품이 품절됐어요`
              : `${what} 상품이 ${soldOut.length}개 있어요`
          }
        >
          {available.length > 0 && (
            <button
              type="button"
              className={soldOutOption}
              disabled={disabled || add.isPending}
              onClick={() => cart.submit(true)}
            >
              {what === "품절" ? "품절" : "여기서 살 수 없는 상품"} 빼고{" "}
              {won(availableTotal)} 담기
            </button>
          )}
          {soldOut.map((product) => (
            <Link
              key={product.id}
              to={similar(product)}
              className={soldOutOption}
            >
              {product.name} 대신 비슷한 상품 보기
            </Link>
          ))}
        </SoldOutBox>
      )}
      {children}
      <button
        type="button"
        className="h-14 rounded-lg bg-neutral-900 text-base font-bold text-white disabled:bg-neutral-300"
        disabled={disabled || available.length === 0 || add.isPending}
        onClick={() => cart.submit(false)}
      >
        {items.length === 0
          ? "담을 상품이 없어요"
          : available.length === 0
            ? `모두 ${what === "품절" ? "품절이에요" : "여기서 살 수 없는 상품이에요"}`
            : label}
      </button>
      <p role="status" className="min-h-5 text-sm text-[#c81e5b]">
        {cart.message || add.error?.message || error}
        {add.isSuccess && !cart.message && (
          <span className="text-neutral-900">
            장바구니에 담았어요.{" "}
            <Link to="/cart" className="font-bold underline">
              장바구니 보기
            </Link>
          </span>
        )}
      </p>
    </>
  );
}

export const soldOutOption =
  "flex min-h-16 items-center gap-3 rounded-lg border border-neutral-300 bg-white px-3.5 py-2.5 text-left text-[15px] font-bold break-keep aria-pressed:border-neutral-900 disabled:text-neutral-400";

/** 품절됐을 때 어떻게 할지 고르는 상자 */
export function SoldOutBox({
  label,
  title,
  children,
}: {
  label: string;
  title: string;
  children: ReactNode;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="flex flex-col gap-3 rounded-[10px] border-2 border-neutral-900 p-4 md:p-6"
    >
      <h2 className="text-lg font-bold break-keep">{title}</h2>
      <p className="text-sm break-keep text-neutral-600">
        빼도 되고, 비슷한 상품을 둘러봐도 돼요
      </p>
      {children}
    </div>
  );
}

/** ponytail: 같은 카테고리와 색에서 품절을 뺀 목록. 추천 모델이 생기면 바꾼다 */
export function similar({ attributes }: Pick<Item, "attributes">) {
  const query = new URLSearchParams({
    category: attributes.category,
    in_stock: "true",
  });
  if (attributes.color) query.set("color", attributes.color.name);
  return `/products?${query}`;
}
