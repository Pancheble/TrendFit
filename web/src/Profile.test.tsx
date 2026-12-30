import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemoryRouter } from "react-router";
import type { ClothesFor, Memory, Remembered, SkinType } from "./api/client";
import { Profile } from "./Profile";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const wish = (
  source: string,
  value: "navy" | "wool" | "black",
): Remembered => ({
  source,
  kind: "wish",
  slot: "bottom",
  after: `${source} 바지`,
  before: null,
  at: "2026-12-24T06:00:00Z",
  chosen: [
    value === "wool"
      ? { attribute: "material", value }
      : { attribute: "color", value },
  ],
  dropped: [],
});
const three = [wish("1", "navy"), wish("2", "wool"), wish("3", "black")];

/** 서버처럼 지운 것은 다음에 받을 때 빠지고, 되돌리면 원래 자리로 돌아온다 */
function open({
  remembered = three,
  owned = [] as Memory["owned"],
  agreed = true,
  signedIn = true,
} = {}) {
  const server = {
    calls: [] as string[],
    gone: new Set<string>(),
    broken: false,
    skin: null as SkinType | null,
    side: null as ClothesFor | null,
    agreed,
  };
  const empty = {
    shoulder: null,
    chest: null,
    waist: null,
    hip: null,
    thigh: null,
  };
  vi.stubGlobal("fetch", async (request: Request) => {
    const { method } = request;
    const path = decodeURIComponent(new URL(request.url).pathname);
    if (method !== "GET") {
      server.calls.push(`${method} ${path}`);
      if (server.broken) return Response.json({ detail: "" }, { status: 500 });
    }
    const source = path.split("/api/me/memory/")[1];
    if (source) {
      if (method === "DELETE") server.gone.add(source);
      else server.gone.delete(source);
      return new Response(null, { status: 204 });
    }
    if (path === "/api/me/skin-type") {
      if (method === "PUT") server.skin = (await request.json()).skin_type;
      if (method === "DELETE") server.skin = null;
      return method === "DELETE"
        ? new Response(null, { status: 204 })
        : Response.json({ skin_type: server.skin });
    }
    if (path === "/api/me/clothes-for") {
      if (method === "PUT") server.side = (await request.json()).clothes_for;
      return Response.json({ clothes_for: server.side });
    }
    if (path === "/api/me/consents") {
      server.agreed = true;
      return new Response(null, { status: 204 });
    }
    if (path === "/api/me/tryon-setup")
      return Response.json({
        consents: [
          {
            kind: "body",
            version: "1",
            text: "동의 문구",
            agreed: server.agreed,
          },
          { kind: "photo", version: "1", text: "사진", agreed: false },
        ],
        body: { height_cm: 170, weight_kg: 60, shoe_mm: 250 },
        person: null,
      });
    if (path === "/api/me/measurements") return Response.json(empty);
    if (path === "/api/me/memory") {
      const left = <T extends { source: string }>(items: T[]) =>
        items.filter((i) => !server.gone.has(i.source));
      return Response.json({
        remembered: left(remembered),
        owned: left(owned),
      });
    }
    if (path === "/api/me" && signedIn)
      return Response.json({ id: "a", email: "a@example.com" });
    return Response.json({ detail: "" }, { status: 401 });
  });
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <MemoryRouter>
        <Profile />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return server;
}

const tastes = () =>
  screen
    .queryAllByRole("button", { name: /지우기$/ })
    .map((b) => b.getAttribute("aria-label"))
    .filter(Boolean);
/** 되돌리기가 어느 줄 사이에 보이는지 */
const lines = () =>
  [
    ...screen
      .getByText("기억하고 있는 것")
      .closest("section")!
      .querySelectorAll("li button"),
  ].map((b) => b.getAttribute("aria-label") ?? b.textContent);
const press = (name: string | RegExp) =>
  fireEvent.click(screen.getByRole("button", { name }));

test("지우면 바로 사라지고, 지운 자리에서 마지막 것부터 되돌린다", async () => {
  const server = open();
  expect(await screen.findByText("1 바지를 찜했어요")).toBeTruthy();
  expect(tastes()).toEqual(["남색 지우기", "울 지우기", "검정 지우기"]);

  press("울 지우기");
  await waitFor(() =>
    expect(lines()).toEqual(["남색 지우기", "되돌리기", "검정 지우기"]),
  );
  expect(
    screen.getAllByRole("status").map((status) => status.textContent),
  ).toContain("지웠어요. 다음 추천부터 안 써요");
  press("검정 지우기");
  await waitFor(() => expect(lines()).toEqual(["남색 지우기", "되돌리기"]));

  press("되돌리기");
  // 목록을 다시 받아 먼저 지운 것이 빠져도 그 자리에 보인다
  await waitFor(() =>
    expect(lines()).toEqual(["남색 지우기", "되돌리기", "검정 지우기"]),
  );
  press("되돌리기");
  await waitFor(() =>
    expect(tastes()).toEqual(["남색 지우기", "울 지우기", "검정 지우기"]),
  );
  expect(screen.queryByRole("button", { name: "되돌리기" })).toBeNull();
  await waitFor(() =>
    expect(server.calls).toEqual([
      "DELETE /api/me/memory/2",
      "DELETE /api/me/memory/3",
      "PUT /api/me/memory/3",
      "PUT /api/me/memory/2",
    ]),
  );
});

test("맞춘 재킷은 이름으로 보이고 지우고 되돌릴 수 있다", async () => {
  const server = open({
    remembered: [
      {
        source: "jacket:1",
        kind: "jacket",
        slot: "outer",
        after: "레더 블랙 블루종",
        before: null,
        at: "2026-12-24T06:00:00Z",
        chosen: [],
        dropped: [],
      },
      ...three,
    ],
  });
  expect(await screen.findByText("레더 블랙 블루종")).toBeTruthy();
  expect(
    screen.getByText(/어울리는 상의와 하의를 먼저 보여 드려요/),
  ).toBeTruthy();

  press("레더 블랙 블루종 지우기");
  await waitFor(() =>
    expect(screen.queryByText("레더 블랙 블루종")).toBeNull(),
  );
  press("되돌리기");
  expect(await screen.findByText("레더 블랙 블루종")).toBeTruthy();
  await waitFor(() =>
    expect(server.calls).toEqual([
      "DELETE /api/me/memory/jacket:1",
      "PUT /api/me/memory/jacket:1",
    ]),
  );
});

test("지우지 못하면 되살리고 알린다", async () => {
  const server = open();
  await screen.findByText("1 바지를 찜했어요");
  server.broken = true;

  press("남색 지우기");

  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("지우지 못했어요");
  // 누른 줄 바로 아래에서 알린다
  expect(alert.closest("li")!.previousElementSibling!.textContent).toContain(
    "1 바지를 찜했어요",
  );
  expect(tastes()).toEqual(["남색 지우기", "울 지우기", "검정 지우기"]);
  expect(screen.queryByRole("button", { name: "되돌리기" })).toBeNull();
});

test("모두 지우면 비었다고 알리면서도 되돌릴 수 있다", async () => {
  open({ remembered: three.slice(0, 1) });
  await screen.findByText("1 바지를 찜했어요");

  press("남색 지우기");

  expect(
    await screen.findByText(
      "기억하고 있는 게 없어요. 찜하거나 사면 여기에 쌓여요",
    ),
  ).toBeTruthy();
  expect(screen.getByRole("button", { name: "되돌리기" })).toBeTruthy();
});

test("가진 상품을 빼고 되돌린다", async () => {
  const product = {
    id: "p",
    kind: "virtual_seller",
    gender: "unknown",
    name: "울 코트",
    price: 1,
    list_price: null,
    brand: null,
    image_url: null,
    stock: 1,
    attributes: {
      category: "outer",
      color: null,
      fit: null,
      pattern: null,
      length: null,
      materials: [],
      moods: [],
    },
  } as const;
  const server = open({
    remembered: [],
    owned: [
      {
        source: "owned:p",
        product: {
          ...product,
          attributes: { ...product.attributes, materials: [], moods: [] },
        },
      },
    ],
  });
  expect(await screen.findByText("1개")).toBeTruthy();

  fireEvent.click(screen.getByLabelText("울 코트 빼기"));
  expect(await screen.findByText("없어요")).toBeTruthy();
  fireEvent.click(screen.getByText("되돌리기"));

  expect(await screen.findByText("1개")).toBeTruthy();
  await waitFor(() =>
    expect(server.calls).toEqual([
      "DELETE /api/me/memory/owned:p",
      "PUT /api/me/memory/owned:p",
    ]),
  );
});

test("피부 타입은 동의해야 고를 수 있고, 고르면 바로 저장되고 지울 수 있다", async () => {
  const server = open({ agreed: false });
  const dry = await screen.findByText("건성");
  const group = dry.closest("fieldset")!;
  expect(group.disabled).toBe(true);

  const skin = group.closest("details")!;
  fireEvent.click(skin.querySelector("input[type=checkbox]")!);
  expect(group.disabled).toBe(false);
  fireEvent.click(dry);

  await waitFor(() => expect(server.skin).toBe("dry"));
  expect(server.calls).toEqual([
    "POST /api/me/consents",
    "PUT /api/me/skin-type",
  ]);
  fireEvent.click(await screen.findByText("피부 타입 지우기"));
  await waitFor(() => expect(server.skin).toBeNull());
  // 저장해 둔 치수도 접힌 줄에 보인다
  expect(screen.getByText("170cm · 60kg · 250mm")).toBeTruthy();
});

test("로그인하지 않으면 로그인하라고 알린다", async () => {
  open({ signedIn: false });

  expect(await screen.findByText(/로그인하면 볼 수 있어요/)).toBeTruthy();
  expect(screen.queryByText("내 정보")).toBeNull();
});

test("추천받을 옷을 고르면 바로 저장되고, 가리지 않기로 되돌린다", async () => {
  const server = open();
  const row = (await screen.findByText("가리지 않아요")).closest("details")!;
  expect(row.textContent).toContain("검색과 상품 목록은 그대로 모두 보여요");
  fireEvent.click(screen.getByRole("button", { name: "남성", hidden: true }));
  await waitFor(() => expect(server.side).toBe("male"));
  expect(server.calls).toEqual(["PUT /api/me/clothes-for"]);
  await waitFor(() =>
    expect(row.querySelector("summary")!.textContent).toContain("남성"),
  );
  fireEvent.click(
    screen.getByRole("button", { name: "가리지 않기", hidden: true }),
  );
  await waitFor(() => expect(server.side).toBeNull());
});
