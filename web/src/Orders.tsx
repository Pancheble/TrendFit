import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { fetchMe } from "./Account";
import { api, type Order } from "./api/client";
import { demoNotice, Thumb } from "./Checkout";
import { won } from "./LookCart";

const statusLabels = {
  paid: "결제 완료",
  canceling: "취소를 확인하는 중이에요",
  canceled: "취소됨",
} satisfies Record<Order["status"], string>;

const statusStyles = {
  paid: "bg-neutral-900 text-white",
  canceling: "bg-neutral-100",
  canceled: "bg-white text-[#c81e5b]",
} satisfies Record<Order["status"], string>;

/** 한 번의 결제에서 나뉜 주문은 만든 시각이 같다(서버가 한 트랜잭션에서 만든다). */
function byPayment(orders: Order[]) {
  const groups = new Map<string, Order[]>();
  for (const order of orders)
    groups.set(order.created_at, [
      ...(groups.get(order.created_at) ?? []),
      order,
    ]);
  return [...groups];
}

export function Orders() {
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const userId = me.data?.id;
  const orders = useQuery({
    queryKey: ["orders", userId],
    enabled: userId !== undefined,
    staleTime: 0,
    refetchInterval: (query) =>
      query.state.data?.some((order) => order.status === "canceling")
        ? 3000
        : false,
    queryFn: async () => {
      const { data } = await api.GET("/api/me/orders");
      if (!data) throw new Error("주문 내역을 불러오지 못했어요");
      return data;
    },
  });
  const owned = useQuery({
    queryKey: ["owned", userId],
    enabled: userId !== undefined,
    staleTime: 0,
    queryFn: async () => {
      const { data } = await api.GET("/api/me/owned");
      if (!data) throw new Error("가진 상품을 불러오지 못했어요");
      return data;
    },
  });

  return (
    <main className="mx-auto flex max-w-[792px] flex-col gap-5 px-4 py-5 md:py-8">
      <div className="flex flex-col gap-1.5">
        <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
          주문 내역
        </h1>
        <p className="text-[15px] break-keep text-neutral-600">
          주문은 판매자별로 나뉘어요
        </p>
      </div>
      {me.data === null && (
        <p>로그인하면 볼 수 있어요. 위의 로그인을 눌러 주세요.</p>
      )}
      {orders.isLoading && <p role="status">불러오는 중이에요</p>}
      {(orders.isError || owned.isError) && (
        <p role="alert">주문 내역을 불러오지 못했어요.</p>
      )}
      {orders.data?.length === 0 && <p>아직 주문이 없어요.</p>}
      {byPayment(orders.data ?? []).map(([createdAt, parts]) => (
        <section
          key={createdAt}
          className="flex flex-col gap-4.5 rounded-[10px] border border-neutral-200 p-4 md:p-6"
        >
          <div className="flex items-baseline justify-between gap-3">
            <h2 className="text-lg font-bold">
              {new Date(createdAt).toLocaleString("ko-KR", {
                dateStyle: "medium",
                timeStyle: "short",
              })}
            </h2>
            <strong className="tabular-nums">
              {won(
                parts
                  .filter((order) => order.status !== "canceled")
                  .reduce((sum, order) => sum + order.total, 0),
              )}
            </strong>
          </div>
          {parts.map((order) => (
            <SellerOrder key={order.id} order={order} />
          ))}
        </section>
      ))}
      {!!owned.data?.length && (
        <section className="flex flex-col gap-3">
          <h2 className="text-lg font-bold">가진 상품 {owned.data.length}개</h2>
          <ul className="flex gap-3 overflow-x-auto">
            {owned.data.map((item) => (
              <li key={`${item.product_id}-${item.size}`} className="flex-none">
                <Link
                  to={`/products/${item.product_id}`}
                  aria-label={`${item.name} ${item.size}`}
                  className="block"
                >
                  <Thumb url={item.image_url} />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
      {!!orders.data?.length && (
        <p className="text-sm text-neutral-600">{demoNotice}</p>
      )}
    </main>
  );
}

function SellerOrder({ order }: { order: Order }) {
  const client = useQueryClient();
  const [asking, setAsking] = useState(false);
  const cancel = useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST(
        "/api/me/orders/{order_id}/cancel",
        { params: { path: { order_id: order.id } } },
      );
      if (data) return;
      const detail = error?.detail;
      throw new Error(
        typeof detail === "string" ? detail : "취소하지 못했어요",
      );
    },
    onSettled: () => {
      for (const key of ["orders", "owned", "product", "products"])
        client.invalidateQueries({ queryKey: [key] });
    },
  });
  const seller = order.seller_name ?? "판매자 정보 없음";

  return (
    <section
      aria-label={`${seller} 주문`}
      className="flex flex-col gap-3.5 border-t border-neutral-200 pt-4.5"
    >
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-[15px] font-bold">{seller}</h3>
        <strong
          role="status"
          className={`flex-none rounded-md px-2.5 py-1.5 text-[13px] ${statusStyles[order.status]}`}
        >
          {statusLabels[order.status]}
        </strong>
      </div>
      <ul className="flex flex-col gap-3">
        {order.lines.map((line) => (
          <li
            key={`${line.product_id}-${line.size}`}
            className="flex items-center gap-3.5"
          >
            <Thumb url={line.image_url} />
            <span className="flex min-w-0 flex-1 flex-col gap-1">
              <Link
                to={`/products/${line.product_id}`}
                className="truncate text-[15px]"
              >
                {line.name}
              </Link>
              <span className="text-sm text-neutral-600">
                사이즈 {line.size} · 수량 {line.quantity}개
              </span>
              <strong className="text-[15px] tabular-nums">
                {won(line.price * line.quantity)}
              </strong>
            </span>
          </li>
        ))}
      </ul>
      {order.status === "paid" && (
        <>
          <button
            type="button"
            aria-expanded={asking}
            className="h-11 self-start rounded-lg border border-neutral-300 px-4.5 text-sm font-bold"
            onClick={() => setAsking(!asking)}
          >
            주문 취소
          </button>
          {asking && (
            <div
              role="group"
              aria-label={`${seller} 주문 취소 확인`}
              className="flex flex-col gap-3 rounded-lg bg-neutral-100 p-4"
            >
              <strong className="text-[15px]">
                {seller}의 주문을 취소할까요?
              </strong>
              <p className="text-sm break-keep text-neutral-600">
                테스트 결제라 실제로 나간 돈은 없어요
              </p>
              <div className="flex gap-2">
                <button
                  type="button"
                  className="h-12 flex-1 rounded-lg border border-neutral-300 bg-white font-bold"
                  onClick={() => setAsking(false)}
                >
                  그만두기
                </button>
                <button
                  type="button"
                  className="h-12 flex-[2] rounded-lg bg-neutral-900 px-2 font-bold text-white tabular-nums disabled:bg-neutral-400"
                  disabled={cancel.isPending}
                  onClick={() => cancel.mutate()}
                >
                  {won(order.total)} 취소하기
                </button>
              </div>
            </div>
          )}
        </>
      )}
      {cancel.isError && <p role="alert">{cancel.error.message}</p>}
    </section>
  );
}
