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
import type { Outfit, OutfitTalk } from "./api/client";
import { OutfitDetail } from "./Outfits";
import { TalkOutfit } from "./Talk";

type Item = Outfit["items"][number];
const item = (id: string, category: Item["attributes"]["category"]): Item => ({
  id,
  kind: "virtual_seller",
  gender: "unknown",
  name: `${id} 상품`,
  price: 10000,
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
  sizes: [{ size: "M", stock: 1, measurements: null }],
});
const jacket = item("재킷", "outer");
const jeans = item("청바지", "bottom");
const skirt = item("치마", "bottom");
const outfit: Outfit = {
  id: "o",
  name: "시험 코디",
  items: [jacket, jeans],
  total: 20000,
  available_total: 20000,
};
const mine: Outfit = { ...outfit, id: "new", items: [jacket, skirt] };
const swapped: OutfitTalk = {
  items: [jacket, skirt],
  pinned: ["재킷"],
  budget: null,
  changed: [{ before: jeans, after: "치마" }],
  total: 20000,
  available_total: 20000,
  reply: "고정했어요: 아우터. 바꿨어요: 하의.",
  options: [],
};

let talked: Record<string, unknown>[];
let saved: { id: string; items: string[] }[];
let answer: () => OutfitTalk;
let loggedIn: boolean;

beforeEach(() => {
  talked = [];
  saved = [];
  answer = () => swapped;
  loggedIn = true;
  vi.stubGlobal("fetch", async (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/me")
      return loggedIn
        ? Response.json({ id: "1", email: "a@example.com" })
        : Response.json({ detail: "" }, { status: 401 });
    if (pathname === "/api/outfits") return Response.json([outfit]);
    if (pathname === "/api/outfits/new") return Response.json(mine);
    if (pathname === "/api/outfits/o/talk") {
      talked.push(await request.json());
      return Response.json(answer());
    }
    if (pathname === "/api/outfits/o/edits") {
      saved.push(await request.json());
      return Response.json(mine, { status: 201 });
    }
    return Response.json([]);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function open() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/outfits/o/talk"]}>
        <Routes>
          <Route path="/outfits/:id/talk" element={<TalkOutfit />} />
          <Route path="/outfits/:id" element={<OutfitDetail />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByRole("listitem", { name: "청바지 상품" });
}
function say(said: string) {
  fireEvent.change(screen.getByLabelText("어떻게 고칠까요"), {
    target: { value: said },
  });
  fireEvent.click(screen.getByRole("button", { name: "말하기" }));
}
const pin = (name: string) =>
  screen.getByRole("button", { name: `${name} 상품 고정` });
const undo = () =>
  screen.getByRole<HTMLButtonElement>("button", { name: "되돌리기" });
const keep = () =>
  screen.getByRole<HTMLButtonElement>("button", { name: "이 코디로 저장" });

test("바뀐 상품에 표시가 붙고, 되돌리면 상품과 고정이 돌아온다", async () => {
  await open();
  expect(screen.getByText(/정해 둔 말만 알아들어요/)).toBeTruthy();
  expect([undo().disabled, keep().disabled]).toEqual([true, true]);

  say("재킷은 그대로, 청바지 대신 치마로");
  const row = await screen.findByRole("listitem", { name: "치마 상품" });
  expect(row.textContent).toContain("바뀌었어요 · 전: 청바지 상품");
  expect(
    screen.getByRole("listitem", { name: "재킷 상품" }).textContent,
  ).not.toContain("바뀌었어요");
  expect(pin("재킷").getAttribute("aria-pressed")).toBe("true");
  expect(talked).toEqual([
    {
      items: ["재킷", "청바지"],
      said: "재킷은 그대로, 청바지 대신 치마로",
      wants: [],
      pinned: [],
      budget: null,
      seen: [],
    },
  ]);

  fireEvent.click(undo());
  expect(screen.getByRole("listitem", { name: "청바지 상품" })).toBeTruthy();
  expect(screen.queryByRole("listitem", { name: "치마 상품" })).toBeNull();
  expect(pin("재킷").getAttribute("aria-pressed")).toBe("false");
  expect([undo().disabled, keep().disabled]).toEqual([true, true]);
});

test("화면에서 고정한 상품과 예산을 말과 함께 보낸다", async () => {
  await open();
  fireEvent.click(pin("재킷"));
  fireEvent.change(screen.getByRole("combobox", { name: "예산" }), {
    target: { value: "100000" },
  });
  say("치마로");
  await screen.findByRole("listitem", { name: "치마 상품" });
  expect(talked[0]).toMatchObject({ pinned: ["재킷"], budget: 100000 });

  say("하의 바꿔 줘");
  await vi.waitFor(() => expect(talked).toHaveLength(2));
  // 지금 입은 것은 빼고, 전에 본 것만 보낸다
  expect(talked[1]).toMatchObject({
    items: ["재킷", "치마"],
    seen: ["청바지"],
  });
});

test("맞는 상품이 없으면 묻고, 고른 대로 조건을 풀어 다시 보낸다", async () => {
  const option = {
    label: "색은 아무거나 괜찮아요",
    wants: [{ part: "bottom" as const, kind: "skirt" as const }],
    pinned: ["재킷"],
    budget: null,
  };
  answer = () => ({
    ...swapped,
    items: outfit.items,
    pinned: [],
    changed: [],
    reply: "맞는 상품이 없어서 바꾸지 않았어요. 조건을 풀까요?",
    options: [option],
  });
  await open();
  say("빨간 치마로");
  const asked = await screen.findByRole("group", { name: "조건 풀기" });
  expect(screen.getByRole("listitem", { name: "청바지 상품" })).toBeTruthy();
  expect(undo().disabled).toBe(true); // 바뀐 것이 없다

  answer = () => swapped;
  fireEvent.click(within(asked).getByRole("button", { name: option.label }));
  await screen.findByRole("listitem", { name: "치마 상품" });
  expect(talked[1]).toMatchObject({
    said: "",
    wants: option.wants,
    pinned: ["재킷"],
  });
  expect(screen.queryByRole("group", { name: "조건 풀기" })).toBeNull();
});

test("저장하면 입어 보고 담을 수 있는 새 코디로 간다", async () => {
  await open();
  say("치마로");
  await screen.findByRole("listitem", { name: "치마 상품" });
  fireEvent.click(keep());

  expect(await screen.findByRole("button", { name: "입어 보기" })).toBeTruthy();
  expect(
    screen.getByRole("button", { name: "20,000원 한 번에 담기" }),
  ).toBeTruthy();
  expect(screen.getByRole("listitem", { name: "치마 상품" })).toBeTruthy();
  expect(saved).toEqual([{ id: expect.any(String), items: ["재킷", "치마"] }]);
});

test("로그인하지 않으면 저장하지 않고 알린다", async () => {
  loggedIn = false;
  await open();
  say("치마로");
  await screen.findByRole("listitem", { name: "치마 상품" });
  fireEvent.click(keep());
  expect(screen.getByText(/로그인하면 저장할 수 있어요/)).toBeTruthy();
  expect(saved).toEqual([]);
});
