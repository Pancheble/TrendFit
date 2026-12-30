import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemoryRouter, useLocation } from "react-router";
import type { Product } from "./api/client";
import { ProductList } from "./ProductList";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** 서버를 흉내 내고, 화면이 부른 주소를 모은다 */
function renderAt(url: string, respond: () => Response) {
  const requests: URLSearchParams[] = [];
  const at = { url: "" };
  vi.stubGlobal("fetch", async (request: Request) => {
    requests.push(new URL(request.url).searchParams);
    return respond();
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  function Spy() {
    const location = useLocation();
    at.url = location.pathname + location.search;
    return null;
  }
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <ProductList />
        <Spy />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { requests, at };
}

const list = (items: Product[]) => () =>
  Response.json({
    items,
    total: items.length,
    real_total: items.filter((p) => p.kind === "real").length,
    brands: ["테스터랩"],
  });

// 계약이 바뀌면 이 상품도 타입 검사에서 걸린다
const lip: Product = {
  id: "00000000-0000-4000-8000-000000000002",
  kind: "virtual_seller",
  gender: "unknown",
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
  stock: 3,
};

test("가격 없는 실제 상품은 품절이 아니라 가격 정보 없음이고 수도 따로 센다", async () => {
  const real: Product = {
    ...lip,
    id: "00000000-0000-4000-8000-000000000003",
    kind: "real",
    gender: "unknown",
    name: "실제 립밤",
    price: null,
    list_price: null,
    stock: 0,
  };
  renderAt("/products", list([lip, real]));

  expect(await screen.findByText("가격 정보 없음")).toBeTruthy();
  expect(screen.queryByText("품절")).toBeNull();
  expect(screen.getByText("가상 입점사 상품 1개 · 실제 상품 1개")).toBeTruthy();
});

test("상품의 이름, 가격, 할인율, 남은 수량이 보이고 상세로 간다", async () => {
  renderAt("/products", list([lip]));

  expect(await screen.findByRole("heading", { name: "벨벳 립" })).toBeTruthy();
  expect(screen.getByText("18,000원")).toBeTruthy();
  expect(screen.getByText("20,000원")).toBeTruthy();
  expect(screen.getByText("10%")).toBeTruthy();
  expect(screen.getByText("남은 수량 3")).toBeTruthy();
  expect(
    screen.getByRole("link", { name: /벨벳 립/ }).getAttribute("href"),
  ).toBe(`/products/${lip.id}`);
});

test("주소의 조건으로 부르고, 고른 조건은 주소에 남는다", async () => {
  const { requests, at } = renderAt(
    "/products?category=lip&color=red&min_price=50000&sort=discount",
    list([lip]),
  );
  await screen.findByRole("heading", { name: "벨벳 립" });

  expect(Object.fromEntries(requests[0]!)).toEqual({
    category: "beauty",
    color: "red",
    min_price: "50000",
    sort: "discount",
    sale: "false",
    offset: "0",
  });
  fireEvent.click(screen.getByRole("button", { name: "살 수 있는 상품만" }));
  expect(at.url).toContain("in_stock=true");
  fireEvent.change(screen.getByRole("combobox"), {
    target: { value: "price_asc" },
  });
  expect(at.url).toContain("sort=price_asc");
});

test.each(["beauty", "lip", "skincare", "haircare"])(
  "분류는 뷰티 하나고 예전 주소(%s)도 뷰티로 연다",
  async (category) => {
    const { requests } = renderAt(
      `/products?category=${category}`,
      list([lip]),
    );
    expect(await screen.findByRole("heading", { name: "뷰티" })).toBeTruthy();
    expect(requests[0]!.get("category")).toBe("beauty");
    expect(
      screen.getAllByRole("button", { name: "뷰티", pressed: true }),
    ).toHaveLength(2); // 넓은 화면의 옆 메뉴와 좁은 화면의 칩
    expect(document.body.textContent).not.toMatch(/메이크업|스킨케어|헤어케어/);
  },
);

test("맞는 상품이 없으면 필터를 풀 수 있다. 정렬은 남는다", async () => {
  const { at } = renderAt(
    "/products?category=top&color=red&sort=discount",
    list([]),
  );

  fireEvent.click(
    await screen.findByRole("button", { name: "필터 모두 풀기" }),
  );
  expect(at.url).toBe("/products?sort=discount");
});

test("주소의 모르는 값은 버린다", async () => {
  const { requests } = renderAt(
    "/products?category=sock&sort=x&max_price=abc",
    list([lip]),
  );
  await screen.findByRole("heading", { name: "벨벳 립" });

  expect(Object.fromEntries(requests[0]!)).toEqual({
    sort: "popular",
    sale: "false",
    offset: "0",
  });
});

test("서버가 실패하면 알리고 다시 불러올 수 있다", async () => {
  renderAt("/products", () =>
    Response.json({ detail: "error" }, { status: 500 }),
  );

  expect((await screen.findByRole("alert")).textContent).toContain(
    "상품을 불러오지 못했어요",
  );
  expect(screen.getByRole("button", { name: "다시 불러오기" })).toBeTruthy();
});

test("색은 그 종류에 있는 것만 보이고, 없는 색은 종류를 바꿀 때 풀린다", async () => {
  const { at } = renderAt("/products?category=top&color=black", list([lip]));
  const names = () =>
    screen
      .queryAllByRole("button")
      .map((button) => button.textContent)
      .filter((name) => ["검정", "빨강"].includes(name ?? ""));
  expect(names()).toEqual(["검정", "빨강"]);

  fireEvent.click(screen.getAllByRole("button", { name: "뷰티" })[0]!);
  expect(at.url).toBe("/products?category=beauty");
  expect(names()).toEqual(["빨강"]);
});

test("성별은 고를 때만 거르고, 화장품에는 묻지 않는다", async () => {
  const { requests, at } = renderAt("/products?category=top", list([lip]));
  await screen.findByRole("heading", { name: "벨벳 립" });
  expect(requests[0]!.has("clothes_for")).toBe(false);

  fireEvent.click(screen.getByRole("button", { name: "남성" }));
  expect(at.url).toContain("clothes_for=male");
  await vi.waitFor(() =>
    expect(requests.at(-1)!.get("clothes_for")).toBe("male"),
  );
  // 화장품으로 옮기면 보이지 않는 조건이 남지 않는다
  fireEvent.click(screen.getAllByRole("button", { name: "뷰티" })[0]!);
  expect(at.url).not.toContain("clothes_for");
  expect(screen.queryByRole("button", { name: "남성" })).toBeNull();
});
