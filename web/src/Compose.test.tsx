import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { ComposedOutfit, Product } from "./api/client";
import { MadeWith, MakeOutfit } from "./Compose";

type Part = Product["attributes"]["category"];
const goods = (id: string, category: Part, price: number | null = 10000) => ({
  id,
  kind: "virtual_seller" as const,
  gender: "unknown" as const,
  name: `${id} 상품`,
  price,
  list_price: null,
  brand: null,
  image_url: null,
  attributes: {
    category,
    color: null,
    fit: null,
    pattern: null,
    length: null,
    materials: [],
    moods: [],
  },
  stock: 1,
  sizes: [],
  trend: null as string | null,
});
const look = (...items: ReturnType<typeof goods>[]): ComposedOutfit => ({
  items,
  total: items.reduce((sum, item) => sum + (item.price ?? 0), 0),
  available_total: 0,
});

let asked: { pinned: string[]; budget?: number; seen: string[] }[];
let answer: (body: (typeof asked)[number]) => Response;

beforeEach(() => {
  asked = [];
  answer = ({ seen }) =>
    Response.json(
      seen.length
        ? [look(goods("새 상의", "top"), goods("바지", "bottom"))]
        : [
            look(goods("상의", "top"), goods("바지", "bottom")),
            look(goods("셔츠", "top", 30000), goods("바지", "bottom")),
          ],
    );
  vi.stubGlobal("fetch", async (request: Request) => {
    if (new URL(request.url).pathname !== "/api/outfits/compose")
      return Response.json({ detail: "" }, { status: 401 });
    const body = await request.json();
    asked.push(body);
    return answer(body);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function open(path: string, page = <MakeOutfit />) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="*" element={page} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

test("가격 정보가 없는 상품을 고정하면 총액에서 뺐다고 알린다", async () => {
  answer = () =>
    Response.json([look(goods("상의", "top"), goods("신발", "shoes", null))]);
  open("/outfits/make?pin=신발");

  expect(await screen.findByText(/총액/, { selector: "p" })).toHaveProperty(
    "textContent",
    expect.stringContaining("10,000원 · 가격 정보 없는 상품 1개 빼고"),
  );
  const shoe = screen.getByRole("listitem", { name: "신발 상품" });
  expect(within(shoe).getByText("가격 정보 없음")).toBeTruthy();
});

test("예산에 맞출 수 없으면 서버가 말한 이유를 그대로 보여 준다", async () => {
  const detail = "고정한 상품(신발)은 가격 정보가 없어서 예산에 맞출 수 없어요";
  answer = () => Response.json({ detail }, { status: 409 });
  open("/outfits/make?pin=신발&budget=100000");

  expect((await screen.findByRole("alert")).textContent).toBe(detail);
});

test("고정한 상품만 두고, 본 상품을 빼고 다시 추천받는다", async () => {
  open("/outfits/make");
  await screen.findByRole("listitem", { name: "상의 상품" });
  const pin = screen.getByRole("button", { name: "바지 상품 고정" });

  fireEvent.click(pin);
  expect(pin.getAttribute("aria-pressed")).toBe("true");
  // 고정만 해서는 코디가 바뀌지 않는다
  expect(asked).toHaveLength(1);

  fireEvent.click(screen.getByRole("button", { name: "나머지 다시 추천" }));
  await screen.findByRole("listitem", { name: "새 상의 상품" });
  expect(asked[1]).toEqual({ pinned: ["바지"], seen: ["상의"] });
  expect(
    screen
      .getByRole("button", { name: "바지 상품 고정" })
      .getAttribute("aria-pressed"),
  ).toBe("true");
});

test("유행하는 키워드의 상품이면 어느 키워드인지 보인다", async () => {
  answer = () =>
    Response.json([
      look(
        { ...goods("재킷", "outer"), trend: "가죽 재킷" },
        goods("상의", "top"),
      ),
    ]);
  open("/outfits/make");

  const jacket = await screen.findByRole("listitem", { name: "재킷 상품" });
  expect(within(jacket).getByText("요즘 유행: 가죽 재킷")).toBeTruthy();
  expect(screen.getAllByText(/요즘 유행/)).toHaveLength(1);
  expect(screen.getByText(/유행과 인기, 색을 보고 골라요/)).toBeTruthy();
});

test("모두 고정하면 다시 추천할 것이 없다", async () => {
  open("/outfits/make?pin=바지&pin=상의");
  const again = await screen.findByRole("button", { name: "모두 고정했어요" });
  expect((again as HTMLButtonElement).disabled).toBe(true);
});

test("예산으로 만들 수 없으면 얼마부터 되는지 보여 준다", async () => {
  open("/outfits/make?pin=바지");
  await screen.findByRole("listitem", { name: "상의 상품" });
  answer = () =>
    Response.json(
      {
        detail: "이 예산으로는 한 벌을 채울 수 없어요. 190,000원부터 돼요",
      },
      { status: 409 },
    );

  fireEvent.change(screen.getByRole("combobox", { name: "예산" }), {
    target: { value: "100000" },
  });

  expect((await screen.findByRole("alert")).textContent).toContain(
    "190,000원부터",
  );
  expect(asked[1]).toEqual({ pinned: ["바지"], budget: 100000, seen: [] });
});

test("다른 코디를 고르면 그 코디가 보인다", async () => {
  open("/outfits/make?pin=바지");
  fireEvent.click(
    await screen.findByRole("button", {
      name: "셔츠 상품, 바지 상품 코디 보기",
    }),
  );
  expect(screen.getByRole("listitem", { name: "셔츠 상품" })).toBeTruthy();
  expect(screen.getByText("40,000원")).toBeTruthy();
});

test("상품 화면에는 그 상품을 고정한 코디가 나오고, 누르면 같은 코디로 간다", async () => {
  open("/", <MadeWith product={goods("바지", "bottom")} />);
  const section = (
    await screen.findByRole("heading", { name: "이 상품으로 만든 코디" })
  ).closest("section")!;

  const links = within(section).getAllByRole("link");
  expect(links.map((link) => link.getAttribute("href"))).toEqual([
    `/outfits/make?pin=바지`,
    `/outfits/make?pin=바지`,
    `/outfits/make?pin=바지&look=1`,
  ]);
  expect(asked).toEqual([{ pinned: ["바지"], seen: [] }]);
});

test("코디의 부위가 아닌 상품에는 묻지도 않는다", async () => {
  open("/", <MadeWith product={goods("크림", "skincare")} />);
  await new Promise((done) => setTimeout(done, 50));
  expect(asked).toEqual([]);
  expect(screen.queryByText("이 상품으로 만든 코디")).toBeNull();
});
