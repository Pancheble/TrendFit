import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import type { Tryon, TryonSetup } from "./api/client";
import { TryOn } from "./TryOn";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const slot = (
  name: Tryon["slots"][number]["slot"],
  locked = false,
): Tryon["slots"][number] => ({
  slot: name,
  product: null,
  hair: null,
  mine: null,
  locked,
});

const base: Tryon = {
  id: "t",
  outfit_id: "o",
  slots: [slot("bottom", true), slot("hair"), slot("lip")],
  image: { url: "/now", sample: true },
  image_pending: false,
  candidate: null,
  total: 0,
  available_total: 0,
};

const ready: TryonSetup = {
  consents: [
    { kind: "body", version: "1", text: "치수 동의", agreed: true },
    { kind: "photo", version: "1", text: "30일 외부 AI", agreed: false },
  ],
  body: { height_cm: 170, weight_kg: 60, shoe_mm: 250 },
  person: "face_round",
  photo_expires_at: null,
};

function open(
  first: Tryon,
  answer: (path: string, body: unknown) => Tryon,
  setup = ready,
) {
  vi.stubGlobal("fetch", async (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/me")
      return Response.json({ id: "1", email: "a@example.com" });
    if (pathname === "/api/products")
      return Response.json({ items: [], total: 0, brands: [] });
    if (pathname === "/api/me/tryon-setup") return Response.json(setup);
    if (pathname === "/api/me/wishlist") return Response.json([]);
    if (request.method === "GET") return Response.json(first);
    return Response.json(answer(pathname, await request.json()));
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/tryon/t"]}>
        <Routes>
          <Route path="/tryon/:id" element={<TryOn />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

test("한 칸을 바꾸고, 이번만으로 고른다", async () => {
  const sent: [string, unknown][] = [];
  open(base, (path, body) => {
    sent.push([path, body]);
    if (path.endsWith("/decision")) return base;
    return {
      ...base,
      candidate: {
        slot: "hair",
        product: null,
        hair: "bob",
        mine: null,
        job_id: "j",
        status: "done",
        image: { url: "/after", sample: true },
      },
    };
  });

  // 가짜 이미지는 예시라고 나온다
  expect(await screen.findByAltText("지금 모습 (예시)")).toBeTruthy();
  expect(screen.getByText(/고정을 풀면 바꿀 수 있어요/)).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "헤어" }));
  fireEvent.click(screen.getByRole("button", { name: "단발" }));
  expect(await screen.findByAltText("헤어 바꾼 모습 (예시)")).toBeTruthy();
  expect(sent[0]).toEqual([
    "/api/tryons/t/swaps",
    {
      job_id: expect.any(String),
      slot: "hair",
      value: "bob",
      elapsed_ms: expect.any(Number),
    },
  ]);

  fireEvent.click(screen.getByRole("button", { name: "이번만" }));
  expect(await screen.findByText(/이번만 쓰고/)).toBeTruthy();
  expect(sent[1]).toEqual([
    "/api/tryons/t/swaps/j/decision",
    { choice: "only_this_time" },
  ]);
});

test("실패하면 전 이미지가 그대로 보인다", async () => {
  open(
    {
      ...base,
      candidate: {
        slot: "hair",
        product: null,
        hair: "bob",
        mine: null,
        job_id: "j",
        status: "failed",
        image: null,
      },
    },
    () => base,
  );
  expect(await screen.findByText(/지금 모습은 그대로예요/)).toBeTruthy();
  expect(screen.getByAltText("지금 모습 (예시)").getAttribute("src")).toBe(
    "/now",
  );
  expect(screen.queryByRole("button", { name: "이번만" })).toBeNull();
});

test("처음이면 치수부터 받고, 동의해야 저장할 수 있다", async () => {
  const consents = ready.consents.map((c) => ({ ...c, agreed: false }));
  open(base, () => base, { ...ready, consents, body: null, person: null });
  const save = await screen.findByRole("button", { name: "저장하고 시작하기" });
  expect((save as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("checkbox"));
  expect((save as HTMLButtonElement).disabled).toBe(false);
  expect(screen.queryByRole("button", { name: "내 사진" })).toBeNull();
});

test("동의해야 사진을 고를 수 있고, 가상 얼굴로도 시작한다", async () => {
  const sent: [string, unknown][] = [];
  open(
    base,
    (path, body) => {
      sent.push([path, body]);
      return base;
    },
    { ...ready, person: null },
  );
  const input = await screen.findByLabelText("사진 올리기");
  expect((input as HTMLInputElement).disabled).toBe(true);
  // 모습을 고르기 전에는 칸을 바꿀 수 없다
  expect(screen.queryByRole("button", { name: "헤어" })).toBeNull();
  fireEvent.click(screen.getByRole("checkbox"));
  expect((input as HTMLInputElement).disabled).toBe(false);

  fireEvent.click(screen.getByRole("button", { name: "가상 얼굴" }));
  fireEvent.click(screen.getByRole("button", { name: "긴 얼굴" }));
  await vi.waitFor(() =>
    expect(sent).toEqual([["/api/tryons/t/person", { person: "face_long" }]]),
  );
});

const product = (
  id: string,
  sizes: [string, number][],
): NonNullable<Tryon["slots"][number]["product"]> => ({
  id,
  kind: "virtual_seller",
  gender: "unknown",
  name: id,
  price: 10000,
  list_price: null,
  brand: null,
  image_url: null,
  attributes: {
    category: "bottom",
    color: null,
    fit: null,
    pattern: null,
    length: null,
    materials: [],
    moods: [],
  },
  stock: sizes.reduce((sum, [, stock]) => sum + stock, 0),
  sizes: sizes.map(([size, stock]) => ({ size, stock, measurements: null })),
});

test("지금 칸의 상품을 사이즈를 골라 담고, 다시 열어도 고른 사이즈가 남는다", async () => {
  const worn: Tryon = {
    ...base,
    slots: [
      {
        ...slot("bottom"),
        product: product("치마", [
          ["S", 1],
          ["M", 1],
        ]),
      },
      slot("hair"),
      { ...slot("lip"), product: product("립", [["단일", 1]]) },
    ],
    total: 20000,
    available_total: 20000,
  };
  const sent: [string, unknown][] = [];
  const answer = (path: string, body: unknown) => {
    sent.push([path, body]);
    return worn;
  };
  open(worn, answer);
  const select = await screen.findByRole("combobox", { name: "치마 사이즈" });
  fireEvent.change(select, { target: { value: "M" } });

  cleanup();
  open(worn, answer);
  const again = await screen.findByRole("combobox", { name: "치마 사이즈" });
  expect((again as HTMLSelectElement).value).toBe("M");

  fireEvent.click(screen.getByRole("button", { name: "이 코디 담기" }));
  await vi.waitFor(() =>
    expect(sent).toEqual([
      [
        "/api/tryons/t/cart",
        { sizes: { 치마: "M", 립: "단일" }, skip_sold_out: false },
      ],
    ]),
  );
});
