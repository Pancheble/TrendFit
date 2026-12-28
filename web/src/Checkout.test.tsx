import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Cart, Order, Payment } from "./api/client";
import { Checkout, CheckoutDone, CheckoutFail } from "./Checkout";
import { Orders } from "./Orders";

const ID = "00000000-0000-4000-8000-000000000044";
const cart: Cart = {
  groups: [
    {
      seller_name: "연습옷장",
      total: 60000,
      items: [
        {
          product_id: "00000000-0000-4000-8000-000000000004",
          size: "M",
          quantity: 2,
          selected: true,
          name: "셔츠",
          brand: null,
          image_url: null,
          price: 30000,
          stock: 5,
          status: "ok",
          amount: 60000,
        },
      ],
    },
  ],
  count: 1,
  list_total: 80000,
  discount: 20000,
  total: 60000,
};
const order: Order = {
  id: "00000000-0000-4000-8000-000000000045",
  seller_name: "연습옷장",
  status: "paid",
  total: 60000,
  created_at: "2026-12-24T11:00:00Z",
  lines: [
    {
      product_id: "00000000-0000-4000-8000-000000000004",
      size: "M",
      quantity: 2,
      price: 30000,
      name: "셔츠",
      brand: null,
      image_url: null,
    },
  ],
};
const payment: Payment = {
  id: ID,
  name: "셔츠",
  amount: 60000,
  status: "pending",
  orders: [],
};

/** 보낸 요청(GET은 빼고). */
let sent: string[];
let answers: Record<string, () => Response>;
const widgets = {
  setAmount: vi.fn(async () => {}),
  renderPaymentMethods: vi.fn(async () => {}),
  renderAgreement: vi.fn(async () => {}),
  requestPayment: vi.fn(async (_: unknown) => {}),
};

beforeEach(() => {
  sent = [];
  answers = {
    "GET /api/me": () => Response.json({ id: "1", email: "a@example.com" }),
    "GET /api/me/cart": () => Response.json(cart),
    "GET /api/payments/config": () =>
      Response.json({ client_key: "test_client" }),
    "POST /api/me/payments": () => Response.json(payment, { status: 201 }),
    [`POST /api/me/payments/${ID}/release`]: () =>
      new Response(null, { status: 204 }),
  };
  vi.stubGlobal("fetch", async (request: Request) => {
    const name = `${request.method} ${new URL(request.url).pathname}`;
    if (request.method !== "GET")
      sent.push(`${name} ${await request.text()}`.trim());
    return answers[name]!();
  });
  const toss = Object.assign(() => ({ widgets: () => widgets }), {
    ANONYMOUS: "ANONYMOUS",
  });
  vi.stubGlobal("TossPayments", toss);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

function open(path: string) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/checkout" element={<Checkout />} />
          <Route path="/checkout/done" element={<CheckoutDone />} />
          <Route path="/checkout/fail/:id" element={<CheckoutFail />} />
          <Route path="/orders" element={<Orders />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function pressPay() {
  const next = await screen.findByRole("button", { name: "다음" });
  await vi.waitFor(() =>
    expect((next as HTMLButtonElement).disabled).toBe(false),
  );
  fireEvent.click(next);
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "60,000원 결제하기" }));
}

test("테스트 결제라고 알리고, 동의한 뒤 화면의 금액으로 결제창을 연다", async () => {
  open("/checkout");
  expect(
    await screen.findByText("데모용 테스트 결제예요. 실제 돈은 나가지 않아요"),
  ).toBeTruthy();
  const next = await screen.findByRole("button", { name: "다음" });
  await vi.waitFor(() =>
    expect((next as HTMLButtonElement).disabled).toBe(false),
  );
  fireEvent.click(next);
  const pay = screen.getByRole("button", { name: "60,000원 결제하기" });

  fireEvent.click(pay);
  expect(screen.getByRole("alert").textContent).toContain("동의해 주세요");
  expect(sent).toEqual([]);

  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(pay);
  await vi.waitFor(() =>
    expect(widgets.requestPayment).toHaveBeenCalledWith({
      orderId: ID,
      orderName: "셔츠",
      successUrl: "http://localhost:3000/checkout/done",
      failUrl: `http://localhost:3000/checkout/fail/${ID}`,
    }),
  );
  expect(sent).toEqual(['POST /api/me/payments {"amount":60000}']);
});

test("결제창을 닫으면 재고를 돌려놓고 이유를 보여 준다", async () => {
  widgets.requestPayment.mockRejectedValueOnce({ code: "USER_CANCEL" });
  open("/checkout");
  await pressPay();

  expect((await screen.findByRole("alert")).textContent).toContain(
    "결제를 그만뒀어요",
  );
  expect(sent[1]).toBe(`POST /api/me/payments/${ID}/release`);
});

test("그 사이 재고가 바뀌었으면 결제창을 열지 않는다", async () => {
  answers["POST /api/me/payments"] = () =>
    Response.json(
      { detail: "셔츠: 방금 재고가 모자라게 됐어요" },
      { status: 409 },
    );
  open("/checkout");
  await pressPay();

  expect((await screen.findByRole("alert")).textContent).toContain("모자라게");
  expect(widgets.requestPayment).not.toHaveBeenCalled();
});

test("결제 키가 없으면 결제할 수 없다고 알린다", async () => {
  answers["GET /api/payments/config"] = () =>
    Response.json({ client_key: null });
  open("/checkout");
  expect(await screen.findByText("지금은 결제할 수 없어요")).toBeTruthy();
});

const done = `/checkout/done?paymentType=NORMAL&orderId=${ID}&paymentKey=key&amount=60000`;

test("승인을 확인하면 판매자별 주문을 보여 준다", async () => {
  answers[`POST /api/me/payments/${ID}/confirm`] = () =>
    Response.json({ ...payment, status: "paid", orders: [order] });
  open(done);

  expect(await screen.findByText("테스트 결제가 끝났어요")).toBeTruthy();
  expect(screen.getByText("연습옷장 · 1개")).toBeTruthy();
  expect(sent).toEqual([
    `POST /api/me/payments/${ID}/confirm {"payment_key":"key","amount":60000}`,
  ]);
});

test("결과를 모르는 동안에는 끝났다고 하지 않는다", async () => {
  answers[`POST /api/me/payments/${ID}/confirm`] = () =>
    Response.json({ ...payment, status: "confirming" });
  open(done);

  expect(await screen.findByText("결제를 확인하고 있어요")).toBeTruthy();
  expect(screen.queryByText("테스트 결제가 끝났어요")).toBeNull();
});

test("거절당하면 서버가 준 이유를 보여 준다", async () => {
  answers[`POST /api/me/payments/${ID}/confirm`] = () =>
    Response.json({ detail: "한도 초과예요" }, { status: 409 });
  open(done);
  expect((await screen.findByRole("alert")).textContent).toBe("한도 초과예요");
});

test("실패하고 돌아오면 재고를 돌려놓고, 주소에 실린 문구는 보이지 않는다", async () => {
  open(
    `/checkout/fail/${ID}?code=REJECT_CARD_COMPANY&message=여기로 송금하세요`,
  );
  expect((await screen.findByRole("alert")).textContent).toContain(
    "카드사에서 거절했어요",
  );
  expect(screen.queryByText(/송금/)).toBeNull();
  await vi.waitFor(() =>
    expect(sent).toEqual([`POST /api/me/payments/${ID}/release`]),
  );
});

test("주문을 취소하면 취소됨으로 바뀌고 가진 상품에서 빠진다", async () => {
  let status: Order["status"] = "paid";
  answers["GET /api/me/orders"] = () => Response.json([{ ...order, status }]);
  answers["GET /api/me/owned"] = () =>
    Response.json(status === "paid" ? order.lines : []);
  answers[`POST /api/me/orders/${order.id}/cancel`] = () => {
    status = "canceled";
    return Response.json({ ...order, status });
  };
  open("/orders");

  expect(await screen.findByText("가진 상품 1개")).toBeTruthy();
  fireEvent.click(await screen.findByRole("button", { name: "주문 취소" }));
  expect(sent).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "60,000원 취소하기" }));

  expect(await screen.findByText("취소됨")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "주문 취소" })).toBeNull();
  await vi.waitFor(() =>
    expect(screen.queryByText("가진 상품 1개")).toBeNull(),
  );
});

test("품절 상품은 빼기로 골라야 결제로 넘어가고, 비슷한 상품도 볼 수 있다", async () => {
  const [group] = cart.groups;
  const soldOut = {
    ...group!.items[0]!,
    size: "L",
    name: "치마",
    status: "sold_out" as const,
  };
  answers["GET /api/me/cart"] = () =>
    Response.json({
      ...cart,
      groups: [{ ...group, items: [...group!.items, soldOut] }],
    });
  answers[`GET /api/products/${soldOut.product_id}`] = () =>
    Response.json({ attributes: { category: "bottom", color: null } });
  open("/checkout");

  expect(await screen.findByText("치마 상품이 품절됐어요")).toBeTruthy();
  const similar = screen.getByRole("link", { name: /비슷한 상품 보기/ });
  await vi.waitFor(() =>
    expect(similar.getAttribute("href")).toBe(
      "/products?category=bottom&in_stock=true",
    ),
  );
  const next = screen.getByRole("button", { name: "다음" });
  await vi.waitFor(() =>
    expect((next as HTMLButtonElement).disabled).toBe(false),
  );
  fireEvent.click(next);
  expect(screen.getByRole("alert").textContent).toContain("먼저 골라 주세요");

  fireEvent.click(screen.getByRole("button", { name: /빼고 1개만 살게요/ }));
  fireEvent.click(next);
  expect(screen.getByRole("checkbox")).toBeTruthy();
});
