import { File } from "node:buffer";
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
import type { Clothing, LensReading, Tryon, TryonSetup } from "./api/client";
import { TryOn } from "./TryOn";

beforeEach(() => {
  // jsdom에는 없다
  URL.createObjectURL = () => "blob:shot";
  URL.revokeObjectURL = () => {};
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const jeans: Clothing = {
  id: "m",
  slot: "bottom",
  color: "blue",
  photo_url: "/api/me/clothes/m/photo",
  expires_at: "2027-01-27T00:00:00Z",
};

const slot = (mine: Clothing | null): Tryon["slots"][number] => ({
  slot: "bottom",
  product: null,
  hair: null,
  mine,
  locked: false,
});

const base: Tryon = {
  id: "t",
  outfit_id: "o",
  slots: [slot(null)],
  image: { url: "/now", sample: true },
  image_pending: false,
  candidate: null,
  total: 0,
  available_total: 0,
};

const setup = (agreed: boolean): TryonSetup => ({
  consents: [
    { kind: "body", version: "1", text: "치수 동의", agreed: true },
    { kind: "photo", version: "1", text: "30일 외부 AI", agreed },
  ],
  body: { height_cm: 170, weight_kg: 60, shoe_mm: 250 },
  person: "face_round",
  photo_expires_at: null,
});

/** 서버를 흉내 낸다. 바꾸는 요청만 "방법 주소"로 모은다 */
async function open({
  found = [],
  tryon = base,
  clothes = [],
  agreed = true,
}: {
  found?: LensReading["found"];
  tryon?: Tryon;
  clothes?: Clothing[];
  agreed?: boolean;
}) {
  const sent: [string, unknown?][] = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const { pathname, search } = new URL(request.url);
    if (request.method === "GET") {
      if (pathname === "/api/me")
        return Response.json({ id: "1", email: "a@example.com" });
      if (pathname === "/api/products")
        return Response.json({ items: [], total: 0, brands: [] });
      if (pathname === "/api/me/tryon-setup")
        return Response.json(setup(agreed));
      if (pathname === "/api/me/wishlist") return Response.json([]);
      if (pathname === "/api/me/clothes") return Response.json(clothes);
      return Response.json(tryon);
    }
    const what = `${request.method} ${pathname}${search}`;
    const json = pathname.startsWith("/api/tryons");
    sent.push(json ? [what, await request.json()] : [what]);
    if (pathname === "/api/me/clothes/read")
      return Response.json({ found, sample: true });
    if (what.startsWith("POST /api/me/clothes?")) return Response.json(jeans);
    if (json) return Response.json(tryon);
    return new Response(null, { status: 204 });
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
  fireEvent.click(
    await screen.findByRole("button", { name: "렌즈로 내 옷 넣기" }),
  );
  const lens = within(screen.getByRole("region", { name: "렌즈" }));
  return { sent, lens };
}

type LensView = Awaited<ReturnType<typeof open>>["lens"];

function shoot(lens: LensView, label = "사진 올리기") {
  // jsdom의 File은 Request의 본문으로 보낼 수 없어 Node의 것을 쓴다
  const file = new File(["x"], "secret-name.jpg", { type: "image/jpeg" });
  fireEvent.change(lens.getByLabelText(label), { target: { files: [file] } });
}

test("알아본 결과를 예시라고 알리고, 고친 값으로 칸에 넣는다", async () => {
  const { sent, lens } = await open({
    found: [{ slot: "bottom", color: "blue" }],
  });
  shoot(lens, "사진 찍기");

  const kind = await lens.findByRole("combobox", { name: "종류" });
  const color = lens.getByRole("combobox", { name: "색" });
  expect((kind as HTMLSelectElement).value).toBe("bottom");
  expect((color as HTMLSelectElement).value).toBe("blue");
  expect(lens.getByText("예시")).toBeTruthy();
  expect(lens.getByText(/진짜로 알아보지 못해요/)).toBeTruthy();

  fireEvent.change(kind, { target: { value: "outer" } });
  fireEvent.change(color, { target: { value: "" } });
  fireEvent.click(lens.getByRole("button", { name: "아우터 칸에 넣기" }));

  await vi.waitFor(() =>
    expect(sent).toEqual([
      ["POST /api/me/clothes/read"],
      ["POST /api/me/clothes?slot=outer"],
      [
        "POST /api/tryons/t/clothes",
        { job_id: expect.any(String), clothing_id: "m" },
      ],
    ]),
  );
  // 파일 이름은 보내지 않는다
  expect(JSON.stringify(sent)).not.toContain("secret-name");
});

test("옷이 없으면 어떻게 할지 묻고, 종류를 직접 고를 수 있다", async () => {
  const { sent, lens } = await open({ found: [] });
  shoot(lens);
  expect(await lens.findByText(/옷을 찾지 못했어요/)).toBeTruthy();
  fireEvent.click(lens.getByRole("button", { name: "다른 사진 고르기" }));
  shoot(lens);
  fireEvent.click(
    await lens.findByRole("button", { name: "종류를 직접 고르기" }),
  );
  const put = lens.getByRole("button", { name: "칸에 넣기" });
  expect((put as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(lens.getByRole("combobox", { name: "종류" }), {
    target: { value: "shoes" },
  });
  fireEvent.click(lens.getByRole("button", { name: "신발 칸에 넣기" }));
  await vi.waitFor(() =>
    expect(sent.map(([what]) => what)).toContain(
      "POST /api/me/clothes?slot=shoes",
    ),
  );
});

test("여러 벌이면 어느 옷인지 묻고 고른 것만 넣는다", async () => {
  const { sent, lens } = await open({
    found: [
      { slot: "top", color: "red" },
      { slot: "bottom", color: "blue" },
    ],
  });
  shoot(lens);
  expect(await lens.findByText(/옷이 2벌 보여요/)).toBeTruthy();
  expect(lens.queryByRole("combobox", { name: "종류" })).toBeNull();
  fireEvent.click(lens.getByRole("button", { name: "빨강 상의" }));
  fireEvent.click(lens.getByRole("button", { name: "상의 칸에 넣기" }));
  await vi.waitFor(() =>
    expect(sent[1]).toEqual(["POST /api/me/clothes?slot=top&color=red"]),
  );
});

test("동의하기 전에는 사진을 고를 수 없다", async () => {
  const { sent, lens } = await open({ agreed: false });
  const input = lens.getByLabelText("사진 올리기") as HTMLInputElement;
  expect(input.disabled).toBe(true);
  expect((lens.getByLabelText("사진 찍기") as HTMLInputElement).disabled).toBe(
    true,
  );
  fireEvent.click(lens.getByRole("checkbox"));
  expect(input.disabled).toBe(false);
  shoot(lens);
  await vi.waitFor(() =>
    expect(sent).toEqual([
      ["POST /api/me/consents"],
      ["POST /api/me/clothes/read"],
    ]),
  );
});

test("입고 있던 내 옷을 지우면 빈 칸으로 다시 그린다", async () => {
  const { sent, lens } = await open({
    tryon: { ...base, slots: [slot(jeans)] },
    clothes: [jeans],
  });
  expect(screen.getByText("내 옷 · 파랑 하의")).toBeTruthy();
  expect(screen.getByText(/내 옷 1벌 빼고/)).toBeTruthy();
  // 내 옷만 있으면 담을 것이 없다
  expect(
    screen.getByRole("button", { name: "담을 상품이 없어요" }),
  ).toBeTruthy();
  const on = await lens.findByRole("button", { name: "파랑 하의 넣기" });
  expect((on as HTMLButtonElement).disabled).toBe(true);

  fireEvent.click(lens.getByRole("button", { name: "파랑 하의 지우기" }));
  await vi.waitFor(() =>
    expect(sent).toEqual([
      ["DELETE /api/me/clothes/m"],
      ["PUT /api/tryons/t/person", { person: "face_round" }],
    ]),
  );
});

test("내 옷은 취향으로 기억하지 않는다고 알리고 '이번만'을 묻지 않는다", async () => {
  await open({
    tryon: {
      ...base,
      candidate: {
        slot: "bottom",
        product: null,
        hair: null,
        mine: jeans,
        job_id: "j",
        status: "done",
        image: { url: "/after", sample: true },
      },
    },
  });
  expect(screen.getByText(/취향으로 기억하지 않고/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "편집이 어색해요" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "이번만" })).toBeNull();
});
