import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemoryRouter } from "react-router";
import { Layout } from "./Layout";
import { rememberSeen } from "./seen";

afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.unstubAllGlobals();
});

function open(path: string) {
  vi.stubGlobal("fetch", async () =>
    Response.json({ detail: "" }, { status: 401 }),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Layout />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return within(screen.getByRole("navigation", { name: "주요 메뉴" }));
}

test("메뉴는 추천이 맨 앞이고 화장품은 뷰티 하나다", () => {
  const menu = open("/");
  expect(menu.getAllByRole("link").map((link) => link.textContent)).toEqual([
    "추천",
    "랭킹",
    "세일",
    "신상",
    "아우터",
    "상의",
    "하의",
    "뷰티",
    "트렌드",
    "코디",
    "AI 검색",
  ]);
  expect(menu.getByRole("link", { current: "page" }).textContent).toBe("추천");
});

test("예전 화장품 주소에서도 뷰티가 켜진다", () => {
  const menu = open("/products?category=skincare");
  expect(menu.getByRole("link", { current: "page" }).textContent).toBe("뷰티");
});

test("바로가기는 홈에만 있고, 본 상품이 있을 때만 그 상품을 보인다", () => {
  open("/");
  const quick = () => screen.queryByRole("group", { name: "바로가기" });
  expect(within(quick()!).queryByRole("link", { name: /최근 본/ })).toBeNull();
  cleanup();

  rememberSeen({ id: "1", name: "울 코트", image_url: null });
  open("/");
  expect(
    screen
      .getByRole("link", { name: "최근 본 상품 울 코트" })
      .getAttribute("href"),
  ).toBe("/products/1");
  cleanup();

  open("/ranking");
  expect(quick()).toBeNull();
});
