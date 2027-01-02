import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import type {
  Chat as Answer,
  ComposedOutfit,
  Conditions,
  Product,
  ProductDetail,
} from "./api/client";
import { Chat } from "./Chat";
import { nothing } from "./Search";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const pants: Product = {
  id: "00000000-0000-4000-8000-000000000001",
  kind: "virtual_seller",
  gender: "unknown",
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
    outfit: { pinned: [], budget: null },
    cosmetics: { include: [], exclude: [] },
    pinned: [],
    unused: [],
    sample: true,
    failed: false,
    limited: false,
    tool: "products",
    products: {
      items: total ? [pants] : [],
      total,
      real_total: 0,
      capped: false,
      brands: [],
      loose: false,
    },
    ranked_at: null,
    reply: null,
    options: [],
    composed: null,
    recommended: null,
    detail: null,
    ...rest,
  };
}

type Sent = {
  said: string;
  conditions: Conditions;
  outfit: Answer["outfit"];
  cosmetics: Answer["cosmetics"];
  tool: Answer["tool"];
  offset: number;
  ranked_at: string | null;
  shown: string[];
  pick?: string;
};
// 코디를 부르지 않았을 때 함께 보내는 것
const alone = {
  outfit: { pinned: [], budget: null },
  cosmetics: { include: [], exclude: [] },
  tool: "products",
  ranked_at: null,
  shown: [],
};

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

// 첫 말 뒤에는 입력이 떠 있는 대화창 안에 있다
function openTalk() {
  const button = screen.queryByRole("button", { name: "이어서 말하기" });
  if (button) fireEvent.click(button);
}

function say(said: string) {
  openTalk();
  fireEvent.change(screen.getByLabelText("어떤 상품을 찾나요"), {
    target: { value: said },
  });
  fireEvent.click(screen.getByRole("button", { name: "말하기" }));
}

const brown: Partial<Conditions> = { kinds: ["pants"], colors: ["brown"] };

test("AI가 한 말을 먼저 보이고, 더 볼 때는 앞쪽의 순서를 이어 받는다", async () => {
  const reply = "갈색 바지로 찾아볼게요.";
  const ranked_at = "2027-01-02T00:00:00Z";
  const sent = show(
    answer(brown, { total: 2, reply, ranked_at }),
    answer(brown, { total: 2, ranked_at }),
  );
  say("갈색 바지");
  const first = await screen.findByText(reply);
  expect(first.nextElementSibling?.textContent).toBe("더했어요: 바지");

  fireEvent.click(screen.getByRole("button", { name: "더 보기" }));
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[1]).toMatchObject({ offset: 1, ranked_at });
  expect(sent[0]!.ranked_at).toBeNull();
});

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
    ...alone,
    said: "검정색으로 바꿔 줘",
    conditions: { ...nothing, ...brown },
    offset: 0,
    shown: [pants.id],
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
    ...alone,
    said: "",
    conditions: { ...nothing, ...brown },
    offset: 0,
  });
  expect(screen.queryByRole("group", { name: "조건 풀기" })).toBeNull();
});

test("추천은 순위 목록으로 보이고, 근거는 상품의 속성만 쓴다. 권한 말로 이어서 좁힌다", async () => {
  const sent = show(answer(brown), answer({ ...brown, max_price: 30000 }));
  say("갈색 바지");
  const rows = await screen.findByRole("list", { name: "찾은 상품" });
  expect(rows.textContent).toContain("1위");
  expect(
    [...screen.getByRole("list", { name: "추천 근거" }).children].map(
      (chip) => chip.textContent,
    ),
  ).toEqual(["하의 (말한 조건)", "갈색 (말한 조건)", "기모"]);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(document.body.textContent).not.toMatch(/점수/);

  fireEvent.click(screen.getByRole("button", { name: "3만 원 이하로" }));
  expect(await screen.findByText("더했어요: 30,000원 이하")).toBeTruthy();
  expect(sent[1]).toMatchObject({ said: "3만 원 이하로", shown: [pants.id] });
});

test("칩을 지우면 읽지 않고 고친 조건으로 다시 찾는다", async () => {
  const sent = show(answer(brown), answer({ kinds: ["pants"] }));
  say("갈색 바지");
  fireEvent.click(await screen.findByRole("button", { name: "갈색 빼기" }));
  expect(await screen.findByText("지웠어요: 갈색")).toBeTruthy();
  expect(sent[1]).toEqual({
    ...alone,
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
  openTalk();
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

// ---------- 코디 ----------
const shirt = { ...pants, id: "s", name: "검정 셔츠", price: 20000 };
const knit = { ...pants, id: "k", name: "흰 니트", price: 50000 };

function look(...items: Product[]): ComposedOutfit {
  const total = items.reduce((sum, item) => sum + (item.price ?? 0), 0);
  return {
    items: items.map((item) => ({ ...item, sizes: [], trend: null })),
    total,
    available_total: total,
  };
}

function outfit(
  pinned: Product[],
  budget: number | null,
  composed: Partial<NonNullable<Answer["composed"]>>,
): Answer {
  return answer(brown, {
    tool: "outfit",
    products: null,
    pinned,
    outfit: { pinned: pinned.map((item) => item.id), budget },
    composed: {
      looks: [],
      unclear: false,
      reason: "",
      options: [],
      ...composed,
    },
  });
}

test("이 바지로 코디를 부르면 보던 상품과 조건을 함께 보내고, 고정과 예산이 이어진다", async () => {
  const looks = [look(pants, shirt), look(pants, knit)];
  const sent = show(
    answer(brown),
    outfit([pants], null, { looks }),
    outfit([pants], 60000, { looks: [looks[0]!] }),
    answer(
      { kinds: ["shirt"] },
      { outfit: { pinned: [pants.id], budget: 60000 }, pinned: [pants] },
    ),
  );
  say("갈색 바지");
  await screen.findByText("더했어요: 갈색");
  say("이 바지에 어울리는 코디");
  expect(await screen.findByText("고정했어요: 기모 와이드 바지")).toBeTruthy();
  expect(screen.getByText("코디 2벌을 만들었어요.")).toBeTruthy();
  expect(sent[1]).toMatchObject({ shown: [pants.id], tool: "products" });
  expect(screen.getByText("49,000원")).toBeTruthy();
  for (const button of screen.getAllByRole("button", {
    name: "기모 와이드 바지 고정",
  }))
    expect(button.getAttribute("aria-pressed")).toBe("true");
  expect(document.body.textContent).not.toMatch(/점수|score/);

  // 코디가 모두 순위대로 보이고, "이 니트"는 보이는 것 전부에서 찾는다
  expect(screen.getByRole("listitem", { name: "1위 코디" })).toBeTruthy();
  expect(screen.getByRole("listitem", { name: "2위 코디" })).toBeTruthy();
  say("6만 원 이하로");
  expect(await screen.findByText("코디 예산: 60,000원까지")).toBeTruthy();
  expect(sent[2]).toMatchObject({
    tool: "outfit",
    outfit: { pinned: [pants.id], budget: null },
    conditions: { ...nothing, ...brown },
    shown: [pants.id, "s", "k"],
  });

  // 다시 상품을 찾아도 코디의 조건은 남는다
  say("셔츠 찾아 줘");
  expect(await screen.findByRole("list", { name: "찾은 상품" })).toBeTruthy();
  expect(sent[3]).toMatchObject({
    tool: "outfit",
    outfit: { pinned: [pants.id], budget: 60000 },
  });
  expect(screen.queryByRole("list", { name: "부른 코디" })).toBeNull();
  expect(screen.getByText("예산 60,000원까지")).toBeTruthy();
});

test("어느 상품인지 분명하지 않으면 보던 상품에서 고르게 한다", async () => {
  const sent = show(
    answer(brown),
    outfit([], null, { unclear: true }),
    outfit([pants], null, { looks: [look(pants, shirt)] }),
  );
  say("갈색 바지");
  await screen.findByText("더했어요: 갈색");
  say("이 바지에 어울리는 코디");
  expect(await screen.findByText(/어느 상품인지 분명하지 않아요/)).toBeTruthy();
  fireEvent.click(
    screen.getByRole("button", { name: "기모 와이드 바지 이 상품으로 코디" }),
  );
  expect(await screen.findByText("코디 1벌을 만들었어요.")).toBeTruthy();
  expect(sent[2]).toMatchObject({ said: "", pick: pants.id });

  // 부르지 않고 찾던 상품으로 돌아간다
  fireEvent.click(screen.getByRole("button", { name: "‹ 찾던 상품 보기" }));
  expect(screen.getByRole("list", { name: "찾은 상품" })).toBeTruthy();
  expect(sent).toHaveLength(3);
});

test("맞는 코디가 없으면 무엇을 풀지 묻고, 고른 것만 푼다", async () => {
  const raised = { pinned: [pants.id], budget: 110000 };
  const sent = show(
    outfit([pants], 50000, {
      reason: "이 예산으로는 한 벌을 채울 수 없어요. 110,000원부터 돼요",
      options: [raised, { pinned: [], budget: 50000 }],
    }),
    outfit([pants], 110000, { looks: [look(pants, shirt)] }),
    outfit([], 110000, { looks: [look(knit)] }),
  );
  say("5만 원 이하 코디");
  expect(
    await screen.findByText(/110,000원부터 돼요. 어떤 조건을 풀까요\?/),
  ).toBeTruthy();
  expect(
    screen.getByRole("button", { name: "기모 와이드 바지 고정 풀기" }),
  ).toBeTruthy();
  expect(sent).toHaveLength(1);
  fireEvent.click(
    screen.getByRole("button", { name: "예산 110,000원까지 올리기" }),
  );
  expect(await screen.findByText("코디 1벌을 만들었어요.")).toBeTruthy();
  expect(sent[1]).toMatchObject({ said: "", outfit: raised, tool: "outfit" });
  expect(screen.queryByRole("group", { name: "코디 조건 풀기" })).toBeNull();

  fireEvent.click(
    screen.getByRole("button", { name: "기모 와이드 바지 고정 빼기" }),
  );
  expect(
    await screen.findByText("고정을 풀었어요: 기모 와이드 바지"),
  ).toBeTruthy();
  expect(sent[2]).toMatchObject({ outfit: { pinned: [], budget: 110000 } });
});

// ---------- 화장품 ----------
type Shelf = NonNullable<Answer["recommended"]>;

const serum = (id: string, name: string): Shelf["found"]["items"][number] => ({
  product: { ...pants, id, name },
  reasons: ["히알루론산이 들어 있어요"],
  research: [],
  ingredients: [],
  source: {
    label: "연습용 전성분",
    sample: true,
    url: null,
    license: null,
    license_url: null,
    fetched_on: null,
  },
});

function shelf(
  cosmetics: Answer["cosmetics"],
  found: Partial<Shelf["found"]> = {},
  rest: Partial<Shelf> = {},
): Answer {
  const names = { hyaluronics: "히알루론산", fragrances: "향료" };
  const keys = [...(cosmetics.include ?? []), ...(cosmetics.exclude ?? [])];
  return answer(brown, {
    tool: "cosmetics",
    products: null,
    cosmetics,
    recommended: {
      found: {
        conditions: cosmetics,
        terms: keys.map((key) => ({
          key,
          name: names[key as keyof typeof names],
          ingredients: [],
        })),
        items: [serum("h", "무향 세럼")],
        total: 1,
        unverified: 0,
        unknown: [],
        ...found,
      },
      options: [],
      empty: false,
      ...rest,
    },
  });
}

test("화장품은 성분 조건이 이어지고, 칩으로 지우고 더 본다", async () => {
  const wanted: Answer["cosmetics"] = {
    category: "skincare",
    include: ["hyaluronics"],
    exclude: ["fragrances"],
  };
  const sent = show(
    answer(brown),
    shelf(wanted, { total: 2 }),
    shelf(wanted, { total: 2, items: [serum("i", "두 번째 세럼")] }),
    shelf({ ...wanted, exclude: [] }),
  );
  say("갈색 바지");
  await screen.findByText("더했어요: 갈색");
  say("향료 뺀 히알루론산 세럼");
  expect(
    await screen.findByText("더했어요: 피부 제품, 히알루론산 넣기, 향료 빼기"),
  ).toBeTruthy();
  expect(screen.getByText("화장품 2개를 찾았어요.")).toBeTruthy();
  expect(screen.getByText("히알루론산이 들어 있어요")).toBeTruthy();
  expect(screen.queryByRole("list", { name: "찾은 상품" })).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "더 보기" }));
  expect(await screen.findByText("두 번째 세럼")).toBeTruthy();
  expect(screen.getByText("무향 세럼")).toBeTruthy();
  expect(sent[2]).toMatchObject({ said: "", offset: 1, cosmetics: wanted });

  fireEvent.click(screen.getByRole("button", { name: "향료 빼기 조건 빼기" }));
  expect(await screen.findByText("지웠어요: 향료 빼기")).toBeTruthy();
  expect(sent[3]).toMatchObject({
    said: "",
    tool: "cosmetics",
    conditions: { ...nothing, ...brown },
    cosmetics: { ...wanted, exclude: [] },
  });
});

test("맞는 화장품이 없으면 풀면 나오는 조건을 묻고, 아예 없으면 없다고 한다", async () => {
  const wanted: Answer["cosmetics"] = {
    category: "haircare",
    include: ["hyaluronics"],
    exclude: [],
  };
  const looser: Answer["cosmetics"] = { ...wanted, category: null };
  const none = { total: 0, items: [] };
  const sent = show(
    shelf(wanted, none, {
      options: [
        {
          label: "머리 제품",
          conditions: {
            skin_type: null,
            include: ["hyaluronics"],
            exclude: [],
            category: null,
          },
          total: 3,
        },
      ],
    }),
    shelf(looser, none, { empty: true }),
  );
  say("히알루론산 샴푸");
  expect(
    await screen.findByText("맞는 화장품이 없어요. 어떤 조건을 풀까요?"),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "머리 제품 풀기 · 3개" }));
  expect(
    await screen.findByText("전성분을 확인한 화장품이 아직 없어요."),
  ).toBeTruthy();
  expect(sent[1]).toMatchObject({ said: "", cosmetics: looser });
});

// ---------- 자세히 ----------
const detail: ProductDetail = {
  ...pants,
  price: null,
  description: "따뜻한 바지예요",
  detail_image_urls: [],
  source: null,
  seller_name: null,
  sizes: [],
  stock_known: true,
};

test("재고를 모르는 상품은 자세히에서 품절이라고 하지 않는다", async () => {
  const sizes = [{ id: pants.id, size: "FREE", stock: 0, measurements: null }];
  const seen = { tool: "detail", products: null } as const;
  const sold = { ...detail, price: 29000, stock: 0, sizes };
  show(
    answer(brown, { ...seen, detail: { ...sold, stock_known: false } }),
    answer(brown, { ...seen, detail: sold }),
  );
  say("이 바지 자세히");
  expect(await screen.findByText(/재고는 확인하지 못했어요/)).toBeTruthy();
  expect(screen.queryByText(/품절/)).toBeNull();
  say("이 바지 자세히");
  expect(await screen.findByText(/품절/)).toBeTruthy();
});

test("자세히 물으면 보던 목록을 두고 상품 하나를 보여 준다", async () => {
  const seen = { tool: "detail", products: null } as const;
  const sent = show(
    answer(brown),
    answer(brown, { ...seen, detail }),
    answer(brown, seen),
  );
  say("갈색 바지");
  await screen.findByText("더했어요: 갈색");
  say("이 바지 자세히 보여 줘");
  const card = await screen.findByRole("region", { name: "상품 자세히" });
  expect(card.textContent).toContain("따뜻한 바지예요");
  expect(card.textContent).toContain("기모");
  expect(card.textContent).toContain("정보 없음"); // 없는 값은 지어내지 않는다
  expect(screen.getByRole("list", { name: "찾은 상품" })).toBeTruthy();
  expect(screen.queryByText("바뀐 조건이 없어요.")).toBeNull();

  say("저거 자세히");
  expect(
    await screen.findByText(/보려는 상품의 이름을 눌러 주세요/),
  ).toBeTruthy();
  expect(sent[2]).toMatchObject({ tool: "products", shown: [pants.id] });
  expect(screen.queryByRole("region", { name: "상품 자세히" })).toBeNull();
});

// ---------- 진짜 AI ----------
test("하루 횟수를 다 쓰면 알리고 보던 것과 조건을 그대로 둔다", async () => {
  const sent = show(
    answer(brown, { sample: false }),
    answer(brown, { limited: true, sample: false, products: null }),
    answer({ kinds: ["pants"] }, { sample: false }),
  );
  say("갈색 바지");
  await screen.findByText("더했어요: 갈색");
  expect(screen.queryByText("예시")).toBeNull();
  say("검정으로");
  expect(
    await screen.findByText(/오늘 말할 수 있는 횟수를 다 썼어요/),
  ).toBeTruthy();
  expect(screen.getByRole("list", { name: "찾은 상품" })).toBeTruthy();
  // 칩은 계속 고칠 수 있다
  fireEvent.click(screen.getByRole("button", { name: "갈색 빼기" }));
  expect(await screen.findByText("지웠어요: 갈색")).toBeTruthy();
  expect(sent[2]!.conditions).toEqual({ ...nothing, kinds: ["pants"] });
});

test("풀 조건이 하나뿐인데 없으면 둘 이상 지우라고 하지 않는다", async () => {
  show(answer({ categories: ["shoes"] }, { total: 0 }));
  say("신발");
  expect(await screen.findByText(/그런 상품이 아직 없어요/)).toBeTruthy();
});

test.each([
  ["로그인한 사람에게만 취향 요약도 보낸다고 알린다", 200, true],
  ["로그인하지 않으면 취향 요약을 말하지 않는다", 401, false],
])("%s", async (_, status, told) => {
  const asked = vi.fn(async () =>
    Response.json(status === 200 ? { email: "a@b.test" } : null, { status }),
  );
  vi.stubGlobal("fetch", asked);
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <Chat />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await waitFor(() => expect(client.getQueryData(["me"])).not.toBeUndefined());
  expect(screen.getByText(/외부 AI가 읽을 수/).textContent).toEqual(
    told
      ? expect.stringContaining("취향 요약")
      : expect.not.stringContaining("취향"),
  );
});
