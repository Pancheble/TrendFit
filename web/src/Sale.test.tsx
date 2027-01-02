import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemoryRouter } from "react-router";
import type { Product } from "./api/client";
import { Sale } from "./Sale";
import { setSide } from "./side";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setSide(undefined);
});

const product = (n: number): Product => ({
  id: String(n),
  kind: "real",
  gender: "unisex",
  name: `할인 상품 ${n}`,
  price: 8_000,
  list_price: 10_000,
  brand: "테스터랩",
  image_url: "/api/product-images/a.png",
  stock: 0,
  attributes: {
    category: "top",
    color: null,
    fit: null,
    pattern: null,
    length: null,
    materials: [],
    moods: [],
  },
});

test("세일 상품만 고른 남녀로 불러, 구역을 나눠 보인다", async () => {
  setSide("male");
  const requests: URLSearchParams[] = [];
  const items = [1, 2, 3, 4].map(product);
  vi.stubGlobal("fetch", async (request: Request) => {
    const url = new URL(request.url);
    // 찜 버튼이 부르는 회원 정보는 센 것에서 뺀다
    if (url.pathname !== "/api/products")
      return Response.json({ detail: "" }, { status: 401 });
    requests.push(url.searchParams);
    return Response.json({
      items,
      total: items.length,
      real_total: items.length,
      brands: ["테스터랩"],
    });
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Sale />
      </MemoryRouter>
    </QueryClientProvider>,
  );

  for (const title of [
    "할인율 높은 특가",
    "브랜드 특가 모음",
    "브랜드별 특가",
    "전체 특가",
  ])
    expect(await screen.findByRole("heading", { name: title })).toBeTruthy();
  for (const request of requests) {
    expect(request.get("sale")).toBe("true");
    expect(request.get("clothes_for")).toBe("male");
  }
});
