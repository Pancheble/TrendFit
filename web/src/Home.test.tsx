import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemoryRouter } from "react-router";
import type { Home as HomeData, Product, Storefront } from "./api/client";
import { Home } from "./Home";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const product = (name: string, category: "bottom" | "lip"): Product => ({
  id: name,
  kind: "virtual_seller",
  gender: "unknown",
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
    popular: {
      items: [{ ...product("검은 바지", "bottom"), trend: null }],
      ranked_at: at,
      judged_at: null,
    },
    tabs: [
      {
        tab: "clothes",
        personal,
        computed_at: at,
        items: [
          {
            product: product("남색 바지 2", "bottom"),
            trend: null,
            reasons: personal
              ? [{ ...wish, attributes: ["color", "fit"] }]
              : [],
          },
          {
            product: product("남색 바지", "bottom"),
            trend: null,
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
          { product: product("카키 바지", "bottom"), reasons: [], trend: null },
        ],
      },
      {
        tab: "makeup",
        personal: false,
        computed_at: at,
        items: [
          { product: product("분홍 립", "lip"), reasons: [], trend: null },
        ],
      },
    ],
  };
}

const empty: Storefront = {
  winter: false,
  ranking: [],
  ranked_at: null,
  shortcuts: [],
  looks: [],
  bands: [],
  outers: { items: [], ranked: 0, kinds: [] },
  beauty: { items: [], ranked: 0 },
};

const mineOf = async () =>
  (await screen.findByRole("heading", { name: "나를 위한 추천" })).closest(
    "section",
  )!;

const shownIn = (section: Element) =>
  [...section.querySelectorAll("li h2")].map((name) => name.textContent);

function open(
  home: () => Response,
  signedIn = true,
  store: Partial<Storefront> = {},
) {
  vi.stubGlobal("fetch", async (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/home") return home();
    if (pathname === "/api/home/storefront")
      return Response.json({ ...empty, ...store });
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
  // 옷 하나와, 기록이 없는 뷰티
  expect(screen.getAllByText("인기순으로 골랐어요")).toHaveLength(2);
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

test("옷과 뷰티를 한 목록에 섞고, 처음에는 두 줄만 보인다", async () => {
  const home = homeOf(false);
  const picks = (name: string, category: "bottom" | "lip", count: number) =>
    Array.from({ length: count }, (_, i) => ({
      product: product(`${name} ${i + 1}`, category),
      reasons: [],
      trend: null,
    }));
  home.tabs[0]!.items = picks("바지", "bottom", 15);
  home.tabs[1]!.items = picks("립", "lip", 9);
  open(() => Response.json(home));

  const mine = await mineOf();
  expect(shownIn(mine).slice(5, 8)).toEqual(["바지 6", "립 1", "바지 7"]);
  expect(shownIn(mine)).toHaveLength(14);
  expect(
    screen.queryByRole("button", { name: /뷰티|메이크업|^옷$/ }),
  ).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "추천 상품 더보기" }));
  // 옷이 끝난 뒤에 립만 이어지지 않게 옷의 수에 맞춘다
  expect(shownIn(mine).slice(14)).toEqual([
    "바지 13",
    "바지 14",
    "바지 15",
    "립 3",
  ]);
  expect(screen.queryByRole("button", { name: "추천 상품 더보기" })).toBeNull();
});

test("서버가 한쪽만 주어도 보인다", async () => {
  const home = homeOf(true);
  home.tabs = [home.tabs[0]!];
  open(() => Response.json(home));

  expect(shownIn(await mineOf())).toEqual([
    "남색 바지 2",
    "남색 바지",
    "카키 바지",
  ]);
});

test("산 것과 찜한 것을 빼서 추천이 없으면 기록이 없다고 하지 않고 이유를 말한다", async () => {
  const home = homeOf(true);
  home.tabs = home.tabs.map((tab) => ({ ...tab, personal: true, items: [] }));
  open(() => Response.json(home));

  expect(
    await screen.findByText(/이미 사거나 찜한 상품은 빼고 보여 드려요/),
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

test("유행하는 상품에는 어느 키워드 때문인지 말하고, 나머지는 인기 덕분이라고 말한다", async () => {
  const home = homeOf(false);
  home.tabs[0]!.items = [
    {
      product: product("울 코트", "bottom"),
      reasons: [],
      trend: "롱코트",
    },
    { product: product("바지", "bottom"), reasons: [], trend: null },
  ];
  home.tabs[1]!.items = [];
  open(() => Response.json(home), false);

  expect(await screen.findByText("롱코트가 유행이라 골랐어요")).toBeTruthy();
  expect(screen.getAllByText("인기순으로 골랐어요")).toHaveLength(1);
  expect(screen.getByText(/유행하는 상품부터 인기순으로/)).toBeTruthy();
});

// ---------- 모두에게 같은 구역 ----------
const coat = product("울 코트", "bottom");
const look = {
  id: "look",
  name: "가죽 재킷 코디",
  items: [{ ...coat, sizes: [] }],
  total: 10_000,
  trends: [
    { name: "가죽 재킷", photo: true },
    { name: "발마칸코트", photo: false },
  ],
};

test("내용이 없는 구역은 제목도 보이지 않는다", async () => {
  open(() => Response.json(homeOf(false)), false);
  await mineOf();

  expect(await screen.findByText(/한 벌씩 채우기/)).toBeTruthy();
  expect(
    screen
      .getAllByRole("heading", { level: 2 })
      .map((heading) => heading.textContent)
      .filter((name) => !/바지|립/.test(name!)),
  ).toEqual(["나를 위한 추천"]);
});

test("시안의 구역이 차례대로 보이고 전체보기는 같은 조건으로 간다", async () => {
  const lip = product("분홍 틴트", "lip");
  open(() => Response.json(homeOf(false)), false, {
    winter: true,
    ranking: [coat],
    ranked_at: "2026-12-24T06:00:00Z",
    shortcuts: [
      { name: "울 코트", kind: "coat", word: "울", image_url: "/coat.png" },
    ],
    looks: [look, { ...look, id: "other", name: "치마 코디" }],
    bands: [
      { items: [lip], ranked: 0, min_price: null, max_price: 30_000 },
      { items: [coat], ranked: 1, min_price: 50_000, max_price: 99_999 },
    ],
    outers: { items: [coat], ranked: 0, kinds: ["coat", "puffer"] },
    beauty: { items: [lip], ranked: 1 },
  });
  await mineOf();

  const titles = [
    "랭킹",
    "지금 뜨는 코디",
    "나를 위한 추천",
    "가격대별 BEST",
    "겨울 아우터 모음",
    "요즘 많이 찾는 뷰티",
  ];
  await screen.findByRole("heading", { name: "랭킹" });
  expect(
    screen
      .getAllByRole("heading", { level: 2 })
      .map((heading) => heading.textContent!)
      .filter((name) => titles.includes(name)),
  ).toEqual(titles);

  const to = (name: string) =>
    decodeURIComponent(
      screen.getByRole("link", { name }).getAttribute("href")!,
    );
  expect(to("가격대별 BEST 전체보기")).toBe("/products?max_price=30000");
  fireEvent.click(screen.getByRole("button", { name: "5-10만원대" }));
  expect(to("가격대별 BEST 전체보기")).toBe(
    "/products?min_price=50000&max_price=99999",
  );
  expect(to("겨울 아우터 모음 전체보기")).toBe(
    "/search?q=겨울+아우터&edited=1&kinds=coat&kinds=puffer",
  );
  expect(to("요즘 많이 찾는 뷰티 전체보기")).toBe("/products?category=beauty");
  expect(
    screen
      .getByRole("navigation", { name: "종류 바로가기" })
      .querySelector("a")!
      .getAttribute("href"),
  ).toBe(
    `/search?${new URLSearchParams({ q: "울 코트", edited: "1", kinds: "coat", text: "울" })}`,
  );

  // 어느 유행을 어떻게 찾았는지 나눠 말하고 "실시간"이라고 하지 않는다
  expect(
    screen.getByText(
      "가죽 재킷이 작년보다 코디 사진에 많이 보여요. 발마칸코트가 요즘 유행이에요",
    ),
  ).toBeTruthy();
  expect(screen.getByRole("heading", { name: "함께 뜨는 코디" })).toBeTruthy();
  expect(screen.getByText(/1시간마다 갱신해요/)).toBeTruthy();
  expect(document.body.textContent).not.toContain("실시간");
});

test("근거가 없으면 뜬다거나 BEST라고 하지 않는다", async () => {
  open(() => Response.json(homeOf(false)), false, {
    looks: [{ ...look, trends: [] }],
    bands: [{ items: [coat], ranked: 0, min_price: null, max_price: 30_000 }],
    outers: { items: [coat], ranked: 0, kinds: [] },
    beauty: { items: [coat], ranked: 0 },
  });

  expect(
    await screen.findByRole("heading", { name: "가격대별 상품" }),
  ).toBeTruthy();
  expect(screen.getByRole("heading", { name: "아우터 모음" })).toBeTruthy();
  expect(document.body.textContent).not.toMatch(/뜨는|BEST|많이 찾는|겨울/);
});

test("지금 만든 코디는 입어 보기 대신 그 코디를 만드는 화면으로 간다", async () => {
  const real = { ...coat, id: "real", kind: "real" as const, price: null };
  open(() => Response.json(homeOf(false)), false, {
    looks: [{ ...look, id: null, items: [{ ...real, sizes: [] }], total: 0 }],
    outers: { items: [real], ranked: 0, kinds: [] },
  });

  const go = await screen.findByRole("link", { name: "코디 보기" });
  expect(go.getAttribute("href")).toBe("/outfits/make?pin=real");
  expect(screen.queryByRole("button", { name: "입어 보기" })).toBeNull();
  // 가격을 모르면 합계를 0원이라 하지 않고, 재고를 모르면 품절이라 하지 않는다
  expect(document.body.textContent).not.toMatch(/^0원|품절/);
  expect(screen.getAllByText("가격 정보 없음").length).toBeGreaterThan(1);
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

test("인기 기록이 없으면 인기순이라고 하지 않는다", async () => {
  const home = homeOf(false);
  home.popular.items = [];
  home.tabs = home.tabs.filter((tab) => tab.tab !== "clothes");
  open(() => Response.json(home), false);

  expect(
    await screen.findByText(/새로 들어온 순서로 보여 드려요/),
  ).toBeTruthy();
  expect(screen.queryByText(/인기/)).toBeNull();
  expect(screen.getByRole("heading", { name: "분홍 립" })).toBeTruthy();
});
