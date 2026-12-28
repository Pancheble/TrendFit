import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { fetchMe } from "./Account";
import { api, type Cart, type CartLine, type Payment } from "./api/client";
import { similar, SoldOutBox, soldOutOption, won } from "./LookCart";
import { openWidgets, type Widgets } from "./toss";

export const demoNotice = "데모용 테스트 결제예요. 실제 돈은 나가지 않아요";

const primary =
  "flex h-14 w-full items-center justify-center rounded-lg bg-neutral-900 text-base font-bold text-white disabled:bg-neutral-300";
const secondary =
  "flex h-14 w-full items-center justify-center rounded-lg border border-neutral-300 bg-white text-base font-bold";

const messageOf = (error: unknown, fallback: string) => {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  return typeof detail === "string" ? detail : fallback;
};

/** 잡아 둔 재고를 바로 돌려놓는다. 못 해도 10분 뒤에는 저절로 돌아온다. */
const release = (paymentId: string) =>
  api
    .POST("/api/me/payments/{payment_id}/release", {
      params: { path: { payment_id: paymentId } },
    })
    .catch(() => undefined);

export function Checkout() {
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const userId = me.data?.id;
  const config = useQuery({
    queryKey: ["payment-config"],
    queryFn: async () => {
      const { data } = await api.GET("/api/payments/config");
      if (!data) throw new Error("결제를 준비하지 못했어요");
      return data;
    },
  });
  // 결제하는 동안에는 재고를 잡아 둬서 장바구니에 품절로 보인다. 그래서 따로 받고,
  // 창을 오갈 때 다시 받지 않는다
  const cart = useQuery({
    queryKey: ["checkout", userId],
    enabled: userId !== undefined,
    gcTime: 0,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    queryFn: async () => {
      const { data } = await api.GET("/api/me/cart");
      if (!data) throw new Error("장바구니를 불러오지 못했어요");
      return data;
    },
  });
  const failed = me.isError || config.isError || cart.isError;

  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 py-5 md:gap-8 md:py-8">
      <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
        주문/결제
      </h1>
      {me.data === null && (
        <p>로그인하면 주문할 수 있어요. 위의 로그인을 눌러 주세요.</p>
      )}
      {failed && <p role="alert">결제를 준비하지 못했어요.</p>}
      {!failed && me.data && !(cart.data && config.data) && (
        <p role="status">불러오는 중이에요</p>
      )}
      {cart.data && config.data && (
        <>
          {config.data.client_key === null ? (
            <Notice title="지금은 결제할 수 없어요">
              <p>
                결제 키가 없어요. 넣는 방법은 README의 테스트 결제에 있어요.
              </p>
              <Link to="/cart" className={secondary}>
                장바구니로
              </Link>
            </Notice>
          ) : cart.data.count === 0 ? (
            <Notice title="주문할 상품이 없어요">
              <SoldOut lines={unavailable(cart.data)} />
              <Link to="/cart" className={secondary}>
                장바구니로
              </Link>
            </Notice>
          ) : (
            <Form
              cart={cart.data}
              clientKey={config.data.client_key}
              onStale={() => cart.refetch()}
            />
          )}
        </>
      )}
    </main>
  );
}

function Form({
  cart,
  clientKey,
  onStale,
}: {
  cart: Cart;
  clientKey: string;
  onStale: () => void;
}) {
  const widgets = useRef<Widgets>(null);
  const [ready, setReady] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [agreed, setAgreed] = useState(false);
  const [paying, setPaying] = useState(false);
  const [error, setError] = useState("");
  const total = cart.total;
  // 살 수 없는 줄이 있으면 빼고 살지 먼저 고른다. 품절이 더 생기면 다시 고른다
  const out = unavailable(cart);
  const outKey = out.map(lineKey).join();
  const [dropped, setDropped] = useState("");
  const undecided = out.length > 0 && dropped !== outKey;
  const askFirst = () => setError("품절 상품을 뺄지 먼저 골라 주세요");

  useEffect(() => {
    let alive = true;
    (async () => {
      const opened = await openWidgets(clientKey);
      if (!alive) return;
      await opened.setAmount({ currency: "KRW", value: total });
      if (!alive) return;
      await Promise.all([
        opened.renderPaymentMethods({ selector: "#payment-methods" }),
        opened.renderAgreement({ selector: "#payment-agreement" }),
      ]);
      if (!alive) return;
      widgets.current = opened;
      setReady(true);
    })().catch(() => {
      if (alive) setError("결제 수단을 불러오지 못했어요. 새로고침해 주세요");
    });
    return () => {
      alive = false;
    };
    // 금액이 바뀌면 pay에서 다시 알린다
  }, [clientKey]);

  async function pay() {
    if (undecided) return askFirst();
    if (!agreed) return setError("주문 내용을 확인하고 동의해 주세요");
    setError("");
    setPaying(true);
    let payment: Payment | undefined;
    try {
      const started = await api.POST("/api/me/payments", {
        body: { amount: total },
      });
      payment = started.data;
      if (!payment) {
        setError(messageOf(started.error, "주문하지 못했어요"));
        return onStale();
      }
      await widgets.current!.setAmount({
        currency: "KRW",
        value: payment.amount,
      });
      await widgets.current!.requestPayment({
        orderId: payment.id,
        orderName: payment.name,
        successUrl: `${window.location.origin}/checkout/done`,
        failUrl: `${window.location.origin}/checkout/fail/${payment.id}`,
      });
    } catch (failure) {
      // 결제창을 닫았거나 약관에 동의하지 않은 때도 여기로 온다
      if (payment) await release(payment.id);
      setError(failText((failure as { code?: string }).code));
      onStale();
    } finally {
      setPaying(false);
    }
  }

  return (
    <div className="grid items-start gap-6 md:grid-cols-[minmax(0,1fr)_380px] md:gap-7">
      <Items cart={cart} />
      <div className="flex min-w-0 flex-col gap-6 md:col-start-1 md:row-start-1">
        <SoldOut
          lines={out}
          drop={{
            count: cart.count,
            on: !undecided,
            toggle: () => {
              setDropped(undecided ? outKey : "");
              setError("");
            },
          }}
        />
        <Step no={1} title="결제 수단" on>
          <div id="payment-methods" />
          <div id="payment-agreement" />
          {!ready && !error && (
            <p role="status">결제 수단을 불러오는 중이에요</p>
          )}
          <p className="text-sm text-neutral-600">{demoNotice}</p>
          {!confirming && (
            <button
              type="button"
              className={primary}
              disabled={!ready}
              onClick={() => {
                if (undecided) return askFirst();
                setError("");
                setConfirming(true);
              }}
            >
              다음
            </button>
          )}
          {!confirming && error && (
            <p role="alert" className="text-sm text-[#c81e5b]">
              {error}
            </p>
          )}
        </Step>
        <Step no={2} title="마지막 확인" on={confirming}>
          {confirming && (
            <>
              <Amount name="상품 금액" value={won(cart.list_total)} />
              <Amount
                name="할인"
                value={`${cart.discount > 0 ? "-" : ""}${won(cart.discount)}`}
                className="text-[15px] text-[#c81e5b]"
              />
              <Amount
                name="결제 금액"
                value={won(total)}
                className="border-t border-neutral-300 pt-3.5 text-xl font-extrabold"
              />
              <label className="flex min-h-11 items-center gap-2.5 text-sm font-semibold">
                <input
                  type="checkbox"
                  className="size-[22px] flex-none accent-neutral-900"
                  checked={agreed}
                  onChange={(event) => {
                    setAgreed(event.target.checked);
                    setError("");
                  }}
                />
                주문 내용을 확인했고 결제에 동의해요
              </label>
              {error && (
                <p role="alert" className="text-sm text-[#c81e5b]">
                  {error}
                </p>
              )}
              <button
                type="button"
                className={`${primary} tabular-nums`}
                disabled={paying}
                onClick={pay}
              >
                {won(total)} 결제하기
              </button>
              <p className="text-[13px] text-neutral-600">
                누르면 상품을 10분 동안 잡아 둬요.
              </p>
            </>
          )}
        </Step>
      </div>
    </div>
  );
}

function Step({
  no,
  title,
  on,
  children,
}: {
  no: number;
  title: string;
  on: boolean;
  children: ReactNode;
}) {
  return (
    <section className="flex flex-col gap-4 rounded-[10px] border border-neutral-200 p-4 md:p-6">
      <div className="flex min-h-11 items-center gap-3">
        <span
          aria-hidden="true"
          className={`grid size-8 flex-none place-items-center rounded-full text-[15px] font-bold ${on ? "bg-neutral-900 text-white" : "bg-[#e6e9ee] text-neutral-600"}`}
        >
          {no}
        </span>
        <h2 className="text-lg font-bold">{title}</h2>
      </div>
      {children}
    </section>
  );
}

function Amount({
  name,
  value,
  className = "text-[15px]",
}: {
  name: string;
  value: string;
  className?: string;
}) {
  return (
    <p className={`flex justify-between gap-3 tabular-nums ${className}`}>
      <span>{name}</span>
      <span>{value}</span>
    </p>
  );
}

const lineKey = (line: CartLine) => `${line.product_id}-${line.size}`;

const picked = (cart: Cart) =>
  cart.groups.flatMap((group) => group.items).filter((line) => line.selected);
const unavailable = (cart: Cart) =>
  picked(cart).filter((line) => line.status !== "ok");

const statusBadge = {
  sold_out: "품절",
  no_price: "가격 정보 없음",
  short: "재고 부족",
  ok: "",
} satisfies Record<CartLine["status"], string>;

function SoldOut({
  lines,
  drop,
}: {
  lines: CartLine[];
  drop?: { count: number; on: boolean; toggle: () => void };
}) {
  if (lines.length === 0) return null;
  const soldOut = lines.every((line) => line.status === "sold_out");
  const what = soldOut ? "품절" : "살 수 없는";
  return (
    <SoldOutBox
      label={`${what} 상품 처리`}
      title={
        soldOut && lines.length === 1
          ? `${lines[0]!.name} 상품이 품절됐어요`
          : `${what} 상품이 ${lines.length}개 있어요`
      }
    >
      {drop && (
        <button
          type="button"
          aria-pressed={drop.on}
          className={soldOutOption}
          onClick={drop.toggle}
        >
          <span
            aria-hidden="true"
            className={`size-5 flex-none rounded-full ${drop.on ? "border-6 border-neutral-900" : "border-2 border-neutral-400"}`}
          />
          <span className="flex flex-col gap-0.5">
            빼고 {drop.count}개만 살게요
            <span className="text-sm font-normal text-neutral-600">
              나머지는 그대로예요
            </span>
          </span>
        </button>
      )}
      {lines.map((line) => (
        <SimilarLink key={lineKey(line)} line={line} />
      ))}
      {lines.some((line) => line.status === "short") && (
        <Link to="/cart" className={soldOutOption}>
          장바구니에서 수량 줄이기
        </Link>
      )}
    </SoldOutBox>
  );
}

function SimilarLink({ line }: { line: CartLine }) {
  // 장바구니 줄에는 속성이 없어 상품을 받아 온다. 못 받으면 전체 목록으로 간다
  const product = useQuery({
    queryKey: ["similar", line.product_id],
    queryFn: async () => {
      const { data } = await api.GET("/api/products/{product_id}", {
        params: { path: { product_id: line.product_id } },
      });
      if (!data) throw new Error();
      return data;
    },
  });
  return (
    <Link
      to={product.data ? similar(product.data) : "/products"}
      className={soldOutOption}
    >
      <Thumb url={line.image_url} />
      {line.name} 대신 비슷한 상품 보기
    </Link>
  );
}

function Items({ cart }: { cart: Cart }) {
  const lines = picked(cart);
  return (
    <aside className="flex min-w-0 flex-col gap-4 rounded-[10px] bg-neutral-100 p-5 md:sticky md:top-4 md:col-start-2 md:p-7">
      <h2 className="flex justify-between gap-3 text-lg font-bold">
        <span>주문 상품 {cart.count}개</span>
        <span className="tabular-nums">{won(cart.total)}</span>
      </h2>
      <ul className="flex flex-col gap-4">
        {lines.map((line) => (
          <li
            key={`${line.product_id}-${line.size}`}
            className="flex items-center gap-3.5"
          >
            <span className={line.status === "ok" ? "" : "opacity-40"}>
              <Thumb url={line.image_url} />
            </span>
            <span className="flex min-w-0 flex-1 flex-col gap-1">
              <span className="truncate text-[15px]">{line.name}</span>
              <span className="text-sm text-neutral-600">
                사이즈 {line.size} · 수량 {line.quantity}개
              </span>
            </span>
            {line.status === "ok" ? (
              <strong className="flex-none text-[15px] tabular-nums">
                {won(line.amount)}
              </strong>
            ) : (
              <span className="flex-none rounded-md bg-neutral-900 px-2.5 py-1.5 text-[13px] font-bold text-white">
                {statusBadge[line.status]}
              </span>
            )}
          </li>
        ))}
      </ul>
    </aside>
  );
}

export function Thumb({ url }: { url: string | null }) {
  return (
    <span className="block size-18 flex-none overflow-hidden rounded-md bg-[#e6e9ee]">
      {url && <img src={url} alt="" className="size-full object-cover" />}
    </span>
  );
}

function Notice({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mx-auto flex w-full max-w-[560px] flex-col gap-5 py-8 text-center md:py-14">
      <h1 className="text-2xl font-extrabold tracking-tight md:text-[30px]">
        {title}
      </h1>
      {children}
    </div>
  );
}

// 주소에 실려 온 문구는 누구나 바꿀 수 있어 보이지 않고, 아는 코드만 우리말로 옮긴다
function failText(code: string | null | undefined) {
  switch (code) {
    case "PAY_PROCESS_CANCELED":
    case "USER_CANCEL":
      return "결제를 그만뒀어요. 재고는 돌려놓았어요";
    case "REJECT_CARD_COMPANY":
      return "카드사에서 거절했어요. 다른 결제 수단으로 해 주세요";
    case "NEED_AGREEMENT_WITH_REQUIRED_TERMS":
      return "결제 서비스의 필수 약관에 동의해 주세요";
    default:
      return "결제하지 못했어요. 다시 해 주세요";
  }
}

const wrongAddress = "주소가 잘못됐어요. 주문 내역에서 결제됐는지 봐 주세요";

/** 결제창에서 인증을 마치고 돌아온 곳. 여기서 승인해야 결제가 끝난다. */
export function CheckoutDone() {
  const client = useQueryClient();
  const [params] = useSearchParams();
  const orderId = params.get("orderId") ?? "";
  const paymentKey = params.get("paymentKey") ?? "";
  const amount = Number(params.get("amount"));
  const valid = !!orderId && !!paymentKey && amount > 0;
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const payment = useQuery({
    queryKey: ["payment", me.data?.id, orderId],
    enabled: !!me.data && valid,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    // 여러 번 보내도 승인은 한 번이다(서버). 결과를 모르면 알 때까지 다시 묻는다
    refetchInterval: (query) =>
      query.state.data?.payment?.status === "confirming" ? 3000 : false,
    queryFn: async () => {
      const { data, error, response } = await api.POST(
        "/api/me/payments/{payment_id}/confirm",
        {
          params: { path: { payment_id: orderId } },
          body: { payment_key: paymentKey, amount },
        },
      );
      // 결제가 안 된 것이 아니라 확인을 못 한 것이다. 다시 물으면 된다
      if (response.status >= 500 || response.status === 401)
        throw new Error("결제를 확인하지 못했어요");
      return {
        payment: data,
        failure: data ? "" : messageOf(error, wrongAddress),
      };
    },
  });
  const done = payment.data?.payment;
  const paid = done?.status === "paid";

  useEffect(() => {
    // 산 상품이 빠진 장바구니와 줄어든 재고를 다시 받는다
    if (paid)
      for (const key of ["cart", "orders", "owned", "product", "products"])
        client.invalidateQueries({ queryKey: [key] });
  }, [paid, client]);

  return (
    <main className="px-4">
      {me.data === null ? (
        <Notice title="로그인이 풀렸어요">
          <p>위에서 다시 로그인하면 결제를 이어서 확인해요.</p>
        </Notice>
      ) : payment.isError ? (
        <Notice title="결제를 확인하지 못했어요">
          <button
            type="button"
            className={secondary}
            onClick={() => payment.refetch()}
          >
            다시 확인하기
          </button>
        </Notice>
      ) : !valid || payment.data?.failure ? (
        <Failed message={payment.data?.failure ?? wrongAddress} />
      ) : !done || !paid ? (
        <Notice title="결제를 확인하고 있어요">
          <p role="status">창을 닫아도 결제는 한 번만 돼요.</p>
        </Notice>
      ) : (
        <Notice title="테스트 결제가 끝났어요">
          <p className="text-[15px] break-keep text-neutral-600">
            주문은 판매자별로 나뉘고, 산 상품은 가진 상품에 들어가요
          </p>
          <div className="flex flex-col gap-4 rounded-[10px] bg-neutral-100 p-5 md:p-7">
            {done.orders.map((order) => (
              <Amount
                key={order.id}
                name={`${order.seller_name ?? "판매자 정보 없음"} · ${order.lines.length}개`}
                value={won(order.total)}
              />
            ))}
          </div>
          <p className="text-sm text-neutral-600">{demoNotice}</p>
          <div className="grid grid-cols-2 gap-2">
            <Link to="/orders" className={secondary}>
              주문 내역
            </Link>
            <Link to="/products" className={primary}>
              계속 쇼핑하기
            </Link>
          </div>
        </Notice>
      )}
    </main>
  );
}

function Failed({ message }: { message: string }) {
  return (
    <Notice title="결제하지 못했어요">
      <p role="alert">{message}</p>
      <div className="grid grid-cols-2 gap-2">
        <Link to="/cart" className={secondary}>
          장바구니로
        </Link>
        <Link to="/checkout" className={primary}>
          다시 결제하기
        </Link>
      </div>
    </Notice>
  );
}

/** 결제창에서 실패하거나 그만두고 돌아온 곳. */
export function CheckoutFail() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const client = useQueryClient();
  useEffect(() => {
    void release(id).then(() =>
      client.invalidateQueries({ queryKey: ["cart"] }),
    );
  }, [id, client]);
  return (
    <main className="px-4">
      <Failed message={failText(params.get("code"))} />
    </main>
  );
}
