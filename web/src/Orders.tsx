import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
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

// 주문 내역 시안이 확정되기 전의 최소 화면(#64)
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
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 py-5 md:gap-8 md:py-8">
      <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
        주문 내역
      </h1>
      {me.data === null && (
        <p>로그인하면 볼 수 있어요. 위의 로그인을 눌러 주세요.</p>
      )}
      {orders.isLoading && <p role="status">불러오는 중이에요</p>}
      {(orders.isError || owned.isError) && (
        <p role="alert">주문 내역을 불러오지 못했어요.</p>
      )}
      {orders.data?.length === 0 && <p>아직 주문이 없어요.</p>}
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
      {orders.data?.map((order) => (
        <OrderCard key={order.id} order={order} />
      ))}
      {!!orders.data?.length && (
        <p className="text-sm text-neutral-600">{demoNotice}</p>
      )}
    </main>
  );
}

function OrderCard({ order }: { order: Order }) {
  const client = useQueryClient();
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
      className="flex flex-col gap-4 rounded-[10px] border border-neutral-200 p-4 md:p-6"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-[17px] font-bold">{seller}</h2>
          <p className="text-sm text-neutral-600">
            {new Date(order.created_at).toLocaleString("ko-KR", {
              dateStyle: "medium",
              timeStyle: "short",
            })}
          </p>
        </div>
        <strong className="text-sm">{statusLabels[order.status]}</strong>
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
            </span>
            <span className="flex-none text-[15px] tabular-nums">
              {won(line.price * line.quantity)}
            </span>
          </li>
        ))}
      </ul>
      <div className="flex items-center justify-between gap-3 border-t border-neutral-200 pt-4">
        <strong className="tabular-nums">{won(order.total)}</strong>
        {order.status === "paid" && (
          <button
            type="button"
            className="h-11 rounded-lg border border-neutral-300 px-4 text-sm font-bold disabled:text-neutral-400"
            disabled={cancel.isPending}
            onClick={() => {
              if (window.confirm(`${seller}의 주문을 취소할까요?`))
                cancel.mutate();
            }}
          >
            주문 취소
          </button>
        )}
      </div>
      {cancel.isError && <p role="alert">{cancel.error.message}</p>}
    </section>
  );
}
