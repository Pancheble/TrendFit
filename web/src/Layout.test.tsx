import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemoryRouter } from "react-router";
import { Layout } from "./Layout";
import { rememberSeen } from "./seen";

afterEach(() => {
  cleanup();
  sessionStorage.clear();
  localStorage.clear();
  vi.unstubAllGlobals();
});

function open(path: string) {
  vi.stubGlobal("scrollTo", () => {});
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
}

const names = (name: string) =>
  within(screen.getByRole("navigation", { name }))
    .getAllByRole("link")
    .map((link) => link.textContent);
const current = (name: string) =>
  within(screen.getByRole("navigation", { name })).getByRole("link", {
    current: "page",
  }).textContent;

test("분류 줄은 랭킹에만 있다", () => {
  for (const path of ["/", "/new", "/sale", "/trends", "/products?menu=top"]) {
    open(path);
    expect(screen.queryByRole("navigation", { name: "카테고리" })).toBeNull();
    cleanup();
  }
  open("/ranking");
  expect(names("카테고리")).toEqual([
    "전체",
    "상의",
    "바지",
    "스커트",
    "원피스/세트",
    "아우터",
    "트레이닝",
    "신발",
    "가방",
    "패션잡화",
    "주얼리",
    "뷰티",
  ]);
  expect(screen.queryByRole("navigation", { name: "소분류" })).toBeNull();
});

test("랭킹에서 대분류를 누르면 소분류 줄이 있다", () => {
  open("/ranking?menu=top.hoodie");
  expect(current("카테고리")).toBe("상의");
  expect(current("소분류")).toBe("후드");
});

test("남성을 고르면 여성 메뉴가 빠지고, 여성을 고르면 구두가 빠진다", () => {
  open("/ranking?menu=shoes");
  const pick = (name: string) => {
    fireEvent.click(screen.getByRole("button", { name: /^남녀 선택/ }));
    fireEvent.click(screen.getByRole("button", { name }));
  };

  pick("남성");
  expect(names("카테고리")).not.toContain("스커트");
  expect(names("소분류")).toContain("로퍼");
  expect(names("소분류")).not.toContain("힐");

  pick("여성");
  expect(names("카테고리")).toContain("스커트");
  expect(names("소분류")).toContain("플랫/로퍼");
  expect(names("소분류")).not.toContain("구두");
});

test("추천 화면에도 남녀 선택이 있다", () => {
  open("/");
  expect(screen.getByRole("button", { name: /^남녀 선택/ })).toBeTruthy();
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
