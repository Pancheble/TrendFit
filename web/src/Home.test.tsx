import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemoryRouter } from "react-router";
import type { Home as HomeData, Product } from "./api/client";
import { Home } from "./Home";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const product = (name: string, category: "bottom" | "lip"): Product => ({
  id: name,
  kind: "virtual_seller",
  name,
  price: 10_000,
  list_price: null,
  brand: null,
  image_url: null,
  stock: 5,
  attributes: {
    category,
    color: null,
    fit: null,
    pattern: null,
    length: null,
    materials: [],
    moods: [],
  },
});

const wish = {
  source: "product:1",
  kind: "wish",
  slot: "bottom",
  after: "남색 바지",
  before: null,
  attributes: ["color", "fit"],
} as const;

function homeOf(personal: boolean): HomeData {
  const at = "2026-12-24T06:00:00Z";
  return {
    popular: { items: [product("검은 바지", "bottom")], ranked_at: at },
    tabs: [
      {
        tab: "clothes",
        personal,
        computed_at: at,
        items: [
          {
            product: product("남색 바지 2", "bottom"),
            reasons: personal
              ? [{ ...wish, attributes: ["color", "fit"] }]
              : [],
          },
          {
            product: product("남색 바지", "bottom"),
            reasons: personal
              ? [
                  {
                    ...wish,
                    source: "swap:1",
                    kind: "swap",
                    before: "검은 바지",
                    attributes: ["color", "fit"],
                  },
                ]
              : [],
          },
          { product: product("카키 바지", "bottom"), reasons: [] },
        ],
      },
      {
        tab: "makeup",
        personal: false,
        computed_at: at,
        items: [{ product: product("분홍 립", "lip"), reasons: [] }],
      },
    ],
  };
}

function open(home: () => Response, signedIn = true) {
  vi.stubGlobal("fetch", async (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/home") return home();
    if (pathname === "/api/me" && signedIn)
      return Response.json({ id: "a", email: "a@example.com" });
    if (pathname === "/api/me/wishlist") return Response.json([]);
    return Response.json({ detail: "" }, { status: 401 });
  });
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <MemoryRouter>
        <Home />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

test("추천마다 근거를 말하고, 근거가 없으면 인기 덕분이라고 말한다", async () => {
  open(() => Response.json(homeOf(true)));

  expect(
    await screen.findByText("색·핏이 같은 남색 바지를 찜했어요"),
  ).toBeTruthy();
  // 고른 상품 자체에는 자기와 같다고 말하지 않는다
  expect(screen.getByText("검은 바지 대신 이 상품을 골랐어요")).toBeTruthy();
  expect(screen.getByText("인기순으로 골랐어요")).toBeTruthy();
  // 방금 한 행동이 아직 안 보일 수 있으니 언제 만든 것인지 말한다
  expect(screen.getByText(/찜하거나 사면 다시 골라요/)).toBeTruthy();
  expect(
    screen.getByRole("link", { name: "기억하고 있는 것 보기" }),
  ).toBeTruthy();
});

test("재킷에 맞춘 추천은 어느 재킷인지 먼저 말한다", async () => {
  const home = homeOf(true);
  home.tabs[0]!.items[0]!.reasons.unshift({
    source: "jacket:1",
    kind: "jacket",
    slot: "outer",
    after: "레더 블랙 블루종",
    before: null,
    attributes: [],
  });
  open(() => Response.json(home));

  const said = await screen.findByText(
    "저장한 레더 블랙 블루종에 맞춰 골랐어요",
  );
  expect(said.nextElementSibling!.textContent).toBe(
    "색·핏이 같은 남색 바지를 찜했어요",
  );
});

test("메이크업 탭을 누르면 화장품만 보이고 위쪽은 그대로다", async () => {
  open(() => Response.json(homeOf(true)));
  fireEvent.click(await screen.findByRole("button", { name: "메이크업" }));

  expect(screen.getByRole("heading", { name: "분홍 립" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "카키 바지" })).toBeNull();
  expect(screen.getByRole("heading", { name: "검은 바지" })).toBeTruthy();
  // 화장품에는 아직 기록이 없다
  expect(screen.getByText(/인기순으로 보여 드려요/)).toBeTruthy();
});

test("산 것과 찜한 것을 빼서 추천이 없으면 기록이 없다고 하지 않고 이유를 말한다", async () => {
  const home = homeOf(true);
  home.tabs[1] = { ...home.tabs[1]!, personal: true, items: [] };
  open(() => Response.json(home));
  fireEvent.click(await screen.findByRole("button", { name: "메이크업" }));

  expect(
    screen.getByText(/이미 사거나 찜한 상품은 빼고 보여 드려요/),
  ).toBeTruthy();
  expect(screen.queryByText(/인기순으로 보여 드려요/)).toBeNull();
});

test("로그인하지 않아도 인기순으로 보이고 근거를 지어내지 않는다", async () => {
  open(() => Response.json(homeOf(false)), false);

  expect(await screen.findByText(/지금은 인기순이에요/)).toBeTruthy();
  expect(screen.getByRole("heading", { name: "카키 바지" })).toBeTruthy();
  expect(
    screen.queryByText(/찜했어요|인기순으로 골랐어요|다시 골라요/),
  ).toBeNull();
});

test("불러오지 못하면 알리고 다시 부를 수 있다", async () => {
  let broken = true;
  open(() =>
    broken
      ? Response.json({ detail: "" }, { status: 500 })
      : Response.json(homeOf(true)),
  );
  expect((await screen.findByRole("alert")).textContent).toContain(
    "홈을 불러오지 못했어요",
  );

  broken = false;
  fireEvent.click(screen.getByRole("button", { name: "다시 불러오기" }));

  expect(await screen.findByText("나를 위한 추천")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
});
