import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import type { ProductDetail as Detail } from "./api/client";
import { ProductDetail } from "./ProductDetail";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const jacket: Detail = {
  id: "00000000-0000-4000-8000-000000000004",
  kind: "virtual_seller",
  gender: "unknown",
  name: "울 재킷",
  price: 80000,
  list_price: 100000,
  brand: "연습옷장",
  image_url: null,
  source: null,
  description: "",
  detail_image_urls: [],
  seller_name: "연습옷장",
  stock: 3,
  stock_known: true,
  attributes: { category: "outer", materials: [], moods: [] },
  sizes: [
    { size: "S", stock: 0, measurements: null },
    { size: "M", stock: 2, measurements: { chest: 52 } },
    { size: "L", stock: 1, measurements: null },
  ],
};

test("품절은 못 고르고, 치수가 없어도 고를 수 있고, 넣으면 차이를 보인다", async () => {
  const sent: string[] = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/outfits/compose") return Response.json([]);
    sent.push(`${request.method} ${path}`);
    if (path === "/api/me")
      return Response.json({ detail: "로그인이 필요해요" }, { status: 401 });
    return Response.json(jacket);
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[`/products/${jacket.id}`]}>
        <Routes>
          <Route path="/products/:id" element={<ProductDetail />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  const soldOut = await screen.findByRole("option", { name: "S · 품절" });
  expect((soldOut as HTMLOptionElement).disabled).toBe(true);
  expect(screen.getByRole("option", { name: "M · 재고 2개" })).toBeTruthy();
  expect(screen.queryByRole("tab", { name: "리뷰" })).toBeNull();
  expect(screen.queryByText(/리뷰|문의/)).toBeNull();

  const pick = screen.getByLabelText("사이즈");
  fireEvent.change(pick, { target: { value: "M" } });
  expect(screen.getByText("핏 확인 불가")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "장바구니" }));
  expect(screen.getByRole("status").textContent).toContain(
    "로그인하면 담을 수 있어요",
  );

  fireEvent.click(screen.getByRole("button", { name: "사이즈" }));
  fireEvent.change(await screen.findByLabelText("가슴둘레"), {
    target: { value: "96" },
  });
  fireEvent.click(screen.getByRole("button", { name: "비교하기" }));
  expect(screen.getByText("가슴둘레 +8cm")).toBeTruthy();

  fireEvent.change(pick, { target: { value: "L" } });
  expect(screen.getByText("핏 확인 불가")).toBeTruthy();

  // 로그인하지 않은 사람의 치수는 서버로 가지 않는다
  expect(sent.filter((line) => line.includes("measurements"))).toEqual([]);
});

test("로그인한 사람은 동의해야 치수를 저장한다", async () => {
  const sent: [string, unknown][] = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/outfits/compose") return Response.json([]);
    if (request.method !== "GET") {
      sent.push([path, await request.json()]);
      return path === "/api/me/consents"
        ? new Response(null, { status: 204 })
        : Response.json({});
    }
    if (path === "/api/me")
      return Response.json({ id: "1", email: "a@example.com" });
    if (path === "/api/me/tryon-setup")
      return Response.json({
        consents: [
          {
            kind: "body",
            version: "2",
            text: "둘레를 저장해요",
            agreed: false,
          },
        ],
      });
    if (path === "/api/me/wishlist") return Response.json([]);
    if (path === "/api/me/measurements") return Response.json({});
    return Response.json(jacket);
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[`/products/${jacket.id}`]}>
        <Routes>
          <Route path="/products/:id" element={<ProductDetail />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  fireEvent.click(await screen.findByRole("button", { name: "사이즈" }));
  fireEvent.change(await screen.findByLabelText("가슴둘레"), {
    target: { value: "96" },
  });
  const save = screen.getByRole("button", { name: "저장하고 비교하기" });
  expect((save as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(save);

  await vi.waitFor(() => expect(sent).toHaveLength(2));
  expect(sent.map(([path]) => path)).toEqual([
    "/api/me/consents",
    "/api/me/measurements",
  ]);
  expect(sent[0]![1]).toEqual({ kind: "body", version: "2" });
});

test("가격 없는 실제 상품은 살 수 없고 출처를 보인다", async () => {
  const real: Detail = {
    ...jacket,
    kind: "real",
    gender: "unknown",
    price: null,
    list_price: null,
    seller_name: null,
    stock: 0,
    sizes: [],
    source: {
      label: "Open Beauty Facts",
      license: "ODbL 1.0",
      license_url: "https://opendatacommons.org/licenses/odbl/1-0/",
      url: "https://world.openbeautyfacts.org/product/1",
      fetched_on: "2026-12-27",
      changes: "분류를 바꿨어요.",
    },
  };
  vi.stubGlobal("fetch", async (request: Request) =>
    new URL(request.url).pathname === "/api/me"
      ? Response.json({ detail: "로그인이 필요해요" }, { status: 401 })
      : Response.json(real),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[`/products/${real.id}`]}>
        <Routes>
          <Route path="/products/:id" element={<ProductDetail />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  expect(await screen.findByText("가격 정보 없음")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "장바구니" })).toBeNull();
  expect(screen.queryByRole("button", { name: "구매하기" })).toBeNull();
  expect(
    screen.getByRole("link", { name: "ODbL 1.0" }).getAttribute("href"),
  ).toBe(real.source!.license_url);
});

test("상세 이미지를 상품정보에 순서대로 보이고, 못 받은 그림은 숨긴다", async () => {
  const urls = ["https://img.example/1.jpg", "https://img.example/2.jpg"];
  vi.stubGlobal("fetch", async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/outfits/compose") return Response.json([]);
    if (path === "/api/me")
      return Response.json({ detail: "로그인이 필요해요" }, { status: 401 });
    return Response.json({ ...jacket, detail_image_urls: urls });
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[`/products/${jacket.id}`]}>
        <Routes>
          <Route path="/products/:id" element={<ProductDetail />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  const shown = await screen.findAllByRole("img", { name: /상세 이미지/ });
  expect(shown.map((img) => img.getAttribute("src"))).toEqual(urls);
  fireEvent.error(shown[0]!);
  expect(screen.getAllByRole("img", { name: /상세 이미지/ })).toEqual([
    shown[1],
  ]);

  fireEvent.click(screen.getByRole("button", { name: "사이즈" }));
  expect(screen.queryByRole("img", { name: /상세 이미지/ })).toBeNull();
});

test("판매처 상품은 품절이 아니라 판매처로 보낸다", async () => {
  const url = "https://www.musinsa.com/products/1";
  vi.stubGlobal("fetch", async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/outfits/compose") return Response.json([]);
    if (path === "/api/me")
      return Response.json({ detail: "로그인이 필요해요" }, { status: 401 });
    return Response.json({
      ...jacket,
      kind: "real",
      gender: "male",
      stock: 0,
      stock_known: false,
      sizes: [],
      seller_name: null,
      source: {
        label: "무신사",
        license: "",
        license_url: "",
        url,
        fetched_on: "2026-12-28",
        changes: "",
      },
    });
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[`/products/${jacket.id}`]}>
        <Routes>
          <Route path="/products/:id" element={<ProductDetail />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  const buy = await screen.findByRole("link", { name: "무신사에서 보기" });
  expect(buy.getAttribute("href")).toBe(url);
  expect(screen.queryByText(/품절/)).toBeNull();
  expect(screen.queryByRole("button", { name: "장바구니" })).toBeNull();
  expect(screen.getByText(/재고와 사이즈는 확인하지 못했어요/)).toBeTruthy();
  expect(screen.getByText("성별").parentElement!.textContent).toContain("남성");
});
