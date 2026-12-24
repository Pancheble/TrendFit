import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import type { Product } from "./api/client";
import { ProductList } from "./ProductList";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderWith(response: Response) {
  vi.stubGlobal("fetch", async () => response);
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ProductList />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

// 계약이 바뀌면 이 상품도 타입 검사에서 걸린다
const lip: Product = {
  id: "00000000-0000-4000-8000-000000000002",
  kind: "virtual_seller",
  name: "벨벳 립",
  price: 18000,
  list_price: 20000,
  brand: "테스터랩",
  image_url: "/api/product-images/tint-red-solid.png",
  attributes: {
    category: "lip",
    color: { name: "red", l: 45, a: 60, b: 30 },
    fit: null,
    pattern: null,
    length: null,
    materials: [],
    moods: ["romantic"],
  },
};

test("상품의 이름, 가격, 아는 속성만 보인다", async () => {
  renderWith(Response.json({ items: [lip] }));

  expect(await screen.findByRole("heading", { name: "벨벳 립" })).toBeTruthy();
  expect(screen.getByText("18,000원")).toBeTruthy();
  expect(screen.getByText("20,000원")).toBeTruthy();
  expect(screen.getByText("테스터랩")).toBeTruthy();
  expect(screen.getByText("가상 입점사 상품")).toBeTruthy();
  expect(
    screen.getAllByRole("definition").map((row) => row.textContent),
  ).toEqual(["립", "빨강", "로맨틱"]);
});

test("서버가 실패하면 알리고 다시 불러올 수 있다", async () => {
  renderWith(Response.json({ detail: "error" }, { status: 500 }));

  expect((await screen.findByRole("alert")).textContent).toContain(
    "상품을 불러오지 못했어요",
  );
  expect(screen.getByRole("button", { name: "다시 불러오기" })).toBeTruthy();
});
