import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { fetchMe } from "./Account";
import { api, type Cart as CartData, type CartLine } from "./api/client";
import { demoNotice } from "./Checkout";
import { won } from "./LookCart";

type Change = { quantity?: number; selected?: boolean } | "remove";

export function Cart() {
  const client = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const userId = me.data?.id;
  const cart = useQuery({
    queryKey: ["cart", userId],
    enabled: userId !== undefined,
    // 가격과 재고가 바뀌었을 수 있으니 열 때마다 다시 받는다
    staleTime: 0,
    queryFn: async () => {
      const { data } = await api.GET("/api/me/cart");
      if (!data) throw new Error("장바구니를 불러오지 못했어요");
      return data;
    },
  });
  const change = useMutation({
    mutationFn: async ({ line, to }: { line: CartLine; to: Change }) => {
      const params = {
        path: { product_id: line.product_id },
        query: { size: line.size },
      };
      const { data, error } =
        to === "remove"
          ? await api.DELETE("/api/me/cart/{product_id}", { params })
          : await api.PATCH("/api/me/cart/{product_id}", { params, body: to });
      if (data) return data;
      const detail = error && "detail" in error ? error.detail : undefined;
      throw new Error(
        typeof detail === "string" ? detail : "장바구니를 바꾸지 못했어요",
      );
    },
    onSuccess: (data) => client.setQueryData(["cart", userId], data),
    // 그 사이에 재고가 바뀌었을 수 있다
    onError: () => client.invalidateQueries({ queryKey: ["cart"] }),
  });
  const data = cart.data;

  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 py-5 md:gap-8 md:py-8">
      <div className="flex items-baseline justify-between gap-3">
        <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
          장바구니
        </h1>
        <Link to="/orders" className="py-2 text-sm underline">
          주문 내역
        </Link>
      </div>
      {me.data === null && (
        <p>로그인하면 담을 수 있어요. 위의 로그인을 눌러 주세요.</p>
      )}
      {cart.isLoading && <p role="status">불러오는 중이에요</p>}
      {cart.isError && <p role="alert">장바구니를 불러오지 못했어요.</p>}
      {change.isError && <p role="alert">{change.error.message}</p>}
      {data?.groups.length === 0 && (
        <div className="flex flex-col items-center gap-4 py-20 text-center">
          <p className="text-lg font-bold">장바구니가 비어 있어요</p>
          <Link
            to="/products"
            className="flex h-13 items-center rounded-lg bg-neutral-900 px-5 font-bold text-white"
          >
            상품 보러 가기
          </Link>
        </div>
      )}
      {!!data?.groups.length && (
        <div className="grid items-start gap-6 md:grid-cols-[minmax(0,1fr)_340px] md:gap-7">
          <div className="flex min-w-0 flex-col gap-6">
            {data.groups.map((group) => (
              <section
                key={group.seller_name ?? ""}
                className="rounded-[10px] border border-neutral-200 p-4 md:p-6"
              >
                <h2 className="mb-4 text-[17px] font-bold">
                  {group.seller_name ?? "판매자 정보 없음"}
                </h2>
                <ul>
                  {group.items.map((line) => (
                    <Line
                      key={`${line.product_id}-${line.size}`}
                      line={line}
                      pending={change.isPending}
                      onChange={(to) => change.mutate({ line, to })}
                    />
                  ))}
                </ul>
                <p className="flex justify-between border-t border-neutral-200 pt-4 text-[15px]">
                  <span>주문 금액</span>
                  <strong className="tabular-nums">{won(group.total)}</strong>
                </p>
              </section>
            ))}
          </div>
          <Summary data={data} />
        </div>
      )}
    </main>
  );
}

const stepStyle = "size-11 text-xl disabled:text-neutral-400";

function Line({
  line,
  pending,
  onChange,
}: {
  line: CartLine;
  pending: boolean;
  onChange: (to: Change) => void;
}) {
  const soldOut = line.status === "sold_out" || line.status === "no_price";
  return (
    <li
      aria-label={`${line.name} ${line.size}`}
      className="flex items-start gap-3 border-t border-neutral-200 py-4 md:items-center md:gap-4"
    >
      <input
        type="checkbox"
        aria-label={`${line.name} ${line.size} 고르기`}
        className="size-[22px] flex-none accent-neutral-900"
        checked={line.selected && !soldOut}
        disabled={soldOut || pending}
        onChange={(event) => onChange({ selected: event.target.checked })}
      />
      <Link
        to={`/products/${line.product_id}`}
        tabIndex={-1}
        aria-hidden="true"
        className="size-21 flex-none overflow-hidden rounded-[14px] bg-[#e6e9ee] md:size-26"
      >
        {line.image_url && (
          <img src={line.image_url} alt="" className="size-full object-cover" />
        )}
      </Link>
      <div className="flex min-w-0 flex-1 flex-col gap-2 md:flex-row md:items-center md:gap-4">
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          {line.brand && (
            <span className="text-[13px] font-bold">{line.brand}</span>
          )}
          <Link
            to={`/products/${line.product_id}`}
            className="text-[15px] break-keep"
          >
            {line.name}
          </Link>
          <span className="text-sm text-neutral-600">사이즈 {line.size}</span>
          {line.status !== "ok" && (
            <span className="text-sm font-semibold text-[#c81e5b]">
              {line.status === "no_price"
                ? "가격 정보가 없어 살 수 없어요. 합계에서 뺐어요"
                : soldOut
                  ? "품절 · 합계에서 뺐어요"
                  : `재고가 ${line.stock}개 남아 합계에서 뺐어요. 수량을 줄여 주세요`}
            </span>
          )}
        </div>
        <strong
          className={`text-[17px] tabular-nums md:order-2 md:w-28 md:text-right ${line.status === "ok" ? "" : "text-neutral-500 line-through"}`}
        >
          {won(line.price === null ? null : line.amount)}
        </strong>
        <div className="flex items-center justify-between gap-4 md:contents">
          <div className="flex flex-none items-center rounded-xl border border-neutral-200 md:order-1">
            <button
              type="button"
              aria-label="수량 줄이기"
              className={stepStyle}
              disabled={pending || soldOut || line.quantity <= 1}
              onClick={() =>
                onChange({
                  quantity: Math.min(line.quantity - 1, line.stock),
                })
              }
            >
              −
            </button>
            <span className="min-w-5 text-center font-semibold">
              {line.quantity}
            </span>
            <button
              type="button"
              aria-label="수량 늘리기"
              className={stepStyle}
              disabled={pending || line.quantity >= line.stock}
              onClick={() => onChange({ quantity: line.quantity + 1 })}
            >
              +
            </button>
          </div>
          <button
            type="button"
            className="h-11 px-2 text-sm text-neutral-600 md:order-3"
            disabled={pending}
            onClick={() => onChange("remove")}
          >
            삭제
          </button>
        </div>
      </div>
    </li>
  );
}

function Summary({ data }: { data: CartData }) {
  return (
    <aside className="flex flex-col gap-4 rounded-[10px] bg-neutral-100 p-5 tabular-nums md:sticky md:top-4 md:p-7">
      <h2 className="text-lg font-bold">결제 예정 금액</h2>
      <p className="flex justify-between text-[15px]">
        <span>상품 금액</span>
        <span>{won(data.list_total)}</span>
      </p>
      <p className="flex justify-between text-[15px] text-[#c81e5b]">
        <span>할인</span>
        <span>
          {data.discount > 0 && "-"}
          {won(data.discount)}
        </span>
      </p>
      <p className="flex justify-between border-t border-neutral-300 pt-3.5 text-xl font-extrabold">
        <span>합계</span>
        <span>{won(data.total)}</span>
      </p>
      {data.count > 0 ? (
        <Link
          to="/checkout"
          className="flex h-14 items-center justify-center rounded-lg bg-neutral-900 text-base font-bold text-white"
        >
          {data.count}개 주문하기
        </Link>
      ) : (
        <button
          type="button"
          disabled
          className="h-14 rounded-lg border border-neutral-300 bg-white text-base font-bold text-neutral-500"
        >
          주문할 상품을 골라 주세요
        </button>
      )}
      <p className="text-[13px] text-neutral-600">{demoNotice}</p>
    </aside>
  );
}
