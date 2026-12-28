import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import type { Chat as Answer, Conditions, Product } from "./api/client";
import { Chat } from "./Chat";
import { nothing } from "./Search";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const pants: Product = {
  id: "00000000-0000-4000-8000-000000000001",
  kind: "virtual_seller",
  name: "기모 와이드 바지",
  price: 29000,
  list_price: 29000,
  brand: "연습옷장",
  image_url: null,
  attributes: {
    category: "bottom",
    color: { name: "brown", l: 40, a: 10, b: 15 },
    fit: null,
    pattern: null,
    length: null,
    materials: ["fleece"],
    moods: [],
  },
  stock: 3,
};

function answer(
  conditions: Partial<Conditions>,
  { total = 1, ...rest }: Partial<Answer> & { total?: number } = {},
): Answer {
  return {
    conditions: { ...nothing, ...conditions },
    unused: [],
    sample: true,
    failed: false,
    tool: "products",
    products: {
      items: total ? [pants] : [],
      total,
      real_total: 0,
      capped: false,
      brands: [],
      loose: false,
    },
    options: [],
    ...rest,
  };
}

type Sent = { said: string; conditions: Conditions; offset: number };

function show(...answers: (Answer | number)[]) {
  const sent: Sent[] = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    if (new URL(request.url).pathname !== "/api/agent/chat")
      return Response.json(null, { status: 401 });
    sent.push((await request.json()) as Sent);
    const next = answers.shift()!;
    return typeof next === "number"
      ? Response.json({ detail: "" }, { status: next })
      : Response.json(next);
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Chat />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return sent;
}

function say(said: string) {
  fireEvent.change(screen.getByLabelText("어떤 상품을 찾나요"), {
    target: { value: said },
  });
  fireEvent.click(screen.getByRole("button", { name: "말하기" }));
}

const brown: Partial<Conditions> = { kinds: ["pants"], colors: ["brown"] };

test("앞의 조건을 함께 보내고, 실제로 바뀐 것만 말한다", async () => {
  const sent = show(
    answer(brown, { unused: ["겨울에"] }),
    answer({ kinds: ["pants"], colors: ["black"] }),
    answer({ kinds: ["pants"] }),
  );
  say("겨울에 입을 갈색 바지");
  expect(await screen.findByText("더했어요: 갈색")).toBeTruthy();
  expect(screen.getByText("더했어요: 바지")).toBeTruthy();
  expect(screen.getByText("조건으로 쓰지 못했어요: '겨울에'")).toBeTruthy();
  expect(screen.getByText("기모 와이드 바지")).toBeTruthy();
  expect(screen.getByText("예시")).toBeTruthy();

  say("검정색으로 바꿔 줘");
  expect(await screen.findByText("바꿨어요: 갈색 → 검정")).toBeTruthy();
  expect(sent[1]).toEqual({
    said: "검정색으로 바꿔 줘",
    conditions: { ...nothing, ...brown },
    offset: 0,
  });

  say("색은 상관없어");
  expect(await screen.findByText("지웠어요: 검정")).toBeTruthy();
  expect(screen.getByText(/지운 것도 다시 나올 수 있어요/)).toBeTruthy();
});

test("맞는 상품이 없으면 풀 조건을 묻고, 고르면 그 조건으로 찾는다", async () => {
  const wanted: Partial<Conditions> = { ...brown, max_price: 10000 };
  const sent = show(
    answer(wanted, {
      total: 0,
      options: [
        {
          group: "price",
          conditions: { ...nothing, ...brown },
          total: 4,
        },
      ],
    }),
    answer(brown),
  );
  say("갈색 바지 만 원 이하");
  expect(
    await screen.findByText("맞는 상품이 없어요. 어떤 조건을 풀까요?"),
  ).toBeTruthy();
  // 고르기 전에는 풀지 않는다
  expect(sent).toHaveLength(1);

  fireEvent.click(
    screen.getByRole("button", { name: "가격(10,000원 이하) 풀기 · 4개" }),
  );
  expect(await screen.findByText("지웠어요: 10,000원 이하")).toBeTruthy();
  expect(sent[1]).toEqual({
    said: "",
    conditions: { ...nothing, ...brown },
    offset: 0,
  });
  expect(screen.queryByRole("group", { name: "조건 풀기" })).toBeNull();
});

test("칩을 지우면 읽지 않고 고친 조건으로 다시 찾는다", async () => {
  const sent = show(answer(brown), answer({ kinds: ["pants"] }));
  say("갈색 바지");
  fireEvent.click(await screen.findByRole("button", { name: "갈색 빼기" }));
  expect(await screen.findByText("지웠어요: 갈색")).toBeTruthy();
  expect(sent[1]).toEqual({
    said: "",
    conditions: { ...nothing, kinds: ["pants"] },
    offset: 0,
  });
});

test("더 보기는 이어서 붙이고 대화에 남기지 않는다", async () => {
  const more = answer(brown, { total: 2 });
  more.products!.items = [{ ...pants, id: "2", name: "두 번째 바지" }];
  const sent = show(answer(brown, { total: 2 }), more);
  say("갈색 바지");
  fireEvent.click(await screen.findByRole("button", { name: "더 보기" }));
  expect(await screen.findByText("두 번째 바지")).toBeTruthy();
  expect(screen.getByText("기모 와이드 바지")).toBeTruthy();
  expect(sent[1]!.offset).toBe(1);
  expect(screen.getByRole("log").children).toHaveLength(1);
});

test("찾지 못하거나 읽지 못해도 기억한 조건은 그대로다", async () => {
  const sent = show(
    answer(brown),
    503,
    answer(brown, { failed: true, sample: false }),
  );
  say("갈색 바지");
  await screen.findByText("더했어요: 갈색");
  say("검정으로");
  expect((await screen.findByRole("alert")).textContent).toContain(
    "조건은 그대로예요",
  );
  fireEvent.click(screen.getByRole("button", { name: "다시 찾기" }));
  expect(
    await screen.findByText("말을 읽지 못해서 조건을 그대로 두었어요."),
  ).toBeTruthy();
  expect(sent.map(({ said }) => said)).toEqual([
    "갈색 바지",
    "검정으로",
    "검정으로",
  ]);
  expect(sent[2]!.conditions).toEqual({ ...nothing, ...brown });
  expect(screen.getByText("예시")).toBeTruthy();
});
