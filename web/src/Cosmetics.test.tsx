import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemoryRouter } from "react-router";
import type { Recommendation } from "./api/client";
import { Cosmetics } from "./Cosmetics";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

type Item = Recommendation["items"][number];
type Body = {
  conditions: Recommendation["conditions"];
  changes: { op: string; value?: string }[];
  said: string;
  offset: number;
};

const item = (name: string, more: Partial<Item> = {}): Item => ({
  product: {
    id: name,
    kind: "virtual_seller",
    gender: "unknown",
    name,
    price: 18000,
    list_price: 18000,
    brand: "테스터랩",
    image_url: null,
    attributes: {
      category: "skincare",
      color: null,
      fit: null,
      pattern: null,
      length: null,
      materials: [],
      moods: [],
    },
    stock: 3,
  },
  reasons: [],
  research: [],
  ingredients: [
    { raw_name: "AQUA", name: "정제수", may_contain: false },
    { raw_name: "처음 보는 추출물", name: null, may_contain: false },
    { raw_name: "CI 77891", name: "티타늄디옥사이드", may_contain: true },
  ],
  source: {
    label: "견본(지어낸 전성분)",
    sample: true,
    url: null,
    license: null,
    license_url: null,
    fetched_on: null,
  },
  ...more,
});

const answer = (more: Partial<Recommendation> = {}): Recommendation => ({
  conditions: { include: [], exclude: [] },
  terms: [],
  items: [item("수분 세럼")],
  total: 1,
  unverified: 0,
  unknown: [],
  ...more,
});
const fragrance = { key: "fragrances", name: "향료", ingredients: ["향료"] };

/** 서버를 흉내 내고, 화면이 보낸 조건을 모은다 */
function open(respond: (body: Body) => Recommendation | Response) {
  const sent: Body[] = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    if (request.method === "GET") return Response.json([fragrance]);
    const body = (await request.json()) as Body;
    sent.push(body);
    const found = respond(body);
    return found instanceof Response ? found : Response.json(found);
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Cosmetics />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return sent;
}

test("전성분과 출처를 보여 주고, 모르는 이름은 적힌 그대로 둔다", async () => {
  open(() =>
    answer({
      unverified: 4,
      items: [
        item("수분 세럼", {
          source: {
            label: "Open Beauty Facts",
            sample: false,
            url: "https://world.openbeautyfacts.org/product/1",
            license: "ODbL 1.0",
            license_url: "https://opendatacommons.org/licenses/odbl/1-0/",
            fetched_on: "2026-12-24",
          },
        }),
      ],
    }),
  );

  expect(
    await screen.findByText(
      "정제수, 처음 보는 추출물, 티타늄디옥사이드(들어 있을 수 있음)",
    ),
  ).toBeTruthy();
  expect(
    screen.getByText(/전성분을 확인하지 못해 뺀 상품 4개/).getAttribute("role"),
  ).toBe("status");
  const source = screen.getByRole("link", { name: "Open Beauty Facts" });
  expect(source.getAttribute("href")).toContain("openbeautyfacts.org/product");
  expect(
    screen.getByRole("link", { name: "ODbL 1.0" }).getAttribute("href"),
  ).toContain("opendatacommons.org");
});

test("지어낸 전성분은 견본이라고 적는다", async () => {
  open(() => answer());

  expect(await screen.findByText(/견본\(지어낸 전성분\)/)).toBeTruthy();
});

test("받은 조건을 들고 있다가 바뀐 것만 보낸다", async () => {
  const held = { include: [], exclude: ["fragrances"] };
  const sent = open(({ changes }) =>
    changes.length
      ? answer({ conditions: held, terms: [fragrance] })
      : answer(),
  );
  await screen.findByText("수분 세럼");

  fireEvent.change(screen.getByRole("searchbox"), {
    target: { value: "향료" },
  });
  fireEvent.click(await screen.findByRole("button", { name: "향료 빼기" }));
  const picked = await screen.findByRole("list", { name: "고른 성분" });
  fireEvent.click(
    within(picked).getByRole("button", { name: "향료 빼기 조건 지우기" }),
  );

  await waitFor(() => expect(sent).toHaveLength(3));
  expect(sent[1]?.changes).toEqual([{ op: "exclude", value: "fragrances" }]);
  expect(sent[2]).toEqual({
    conditions: held,
    changes: [{ op: "forget", value: "fragrances" }],
    said: "",
    offset: 0,
  });
});

test("빠르게 이어 눌러도 앞의 답을 받은 조건에 이어서 고친다", async () => {
  const sent = open(({ conditions, changes }) =>
    answer({
      conditions: {
        ...conditions,
        ...Object.fromEntries(changes.map((c) => [c.op, c.value])),
      },
    }),
  );
  await screen.findByText("수분 세럼");

  fireEvent.click(screen.getByRole("button", { name: "건성" }));
  fireEvent.click(screen.getByRole("button", { name: "지성" }));

  await waitFor(() => expect(sent).toHaveLength(3));
  expect(sent[2]?.conditions.skin_type).toBe("dry");
  expect(sent[2]?.changes).toEqual([{ op: "skin_type", value: "oily" }]);
});

test("말로 고른 종류는 분류로 나누지 않고, 지울 수 있는 조건으로 보인다", async () => {
  const sent = open(({ said }) =>
    answer({
      conditions: {
        category: said ? "haircare" : null,
        include: [],
        exclude: [],
      },
    }),
  );
  await screen.findByText("수분 세럼");
  expect(screen.queryByRole("list", { name: "고른 종류" })).toBeNull();

  fireEvent.change(screen.getByRole("textbox"), { target: { value: "샴푸" } });
  fireEvent.submit(screen.getByRole("textbox").closest("form")!);
  fireEvent.click(
    await screen.findByRole("button", { name: "머리 제품 빼기" }),
  );

  await waitFor(() =>
    expect(screen.queryByRole("list", { name: "고른 종류" })).toBeNull(),
  );
  expect(sent.at(-1)?.changes?.[0]?.op).toBe("category");
});

test("더 보기는 앞의 상품에 이어 붙인다", async () => {
  const sent = open(({ offset }) =>
    answer({ total: 2, items: [item(offset ? "둘째" : "첫째")] }),
  );
  await screen.findByText("첫째");

  fireEvent.click(screen.getByRole("button", { name: "더 보기" }));

  expect(await screen.findByText("둘째")).toBeTruthy();
  expect(screen.getByText("첫째")).toBeTruthy();
  expect(sent[1]?.offset).toBe(1);
  expect(screen.queryByRole("button", { name: "더 보기" })).toBeNull();
});

test("실패하면 알리고, 다시 부르면 같은 조건을 다시 보낸다", async () => {
  let broken = false;
  const sent = open(() =>
    broken ? Response.json({ detail: "오류" }, { status: 500 }) : answer(),
  );
  await screen.findByText("수분 세럼");

  broken = true;
  fireEvent.click(screen.getByRole("button", { name: "지성" }));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "화장품을 불러오지 못했어요",
  );
  expect(screen.getByText("수분 세럼")).toBeTruthy();

  broken = false;
  fireEvent.click(screen.getByRole("button", { name: "다시 불러오기" }));
  await waitFor(() => expect(sent).toHaveLength(3));
  expect(sent[2]?.changes).toEqual([{ op: "skin_type", value: "oily" }]);
});

test("말로 이어서 고치고, 반영하지 못한 말을 알려 준다", async () => {
  const sent = open((body) =>
    answer(
      body.said.includes("향료")
        ? {
            conditions: { include: [], exclude: ["fragrances"] },
            terms: [fragrance],
          }
        : body.said
          ? { conditions: body.conditions, unknown: ["에센셜오일"] }
          : {},
    ),
  );
  await screen.findByText("수분 세럼");
  const say = (said: string) => {
    fireEvent.change(screen.getByLabelText("말로 찾기"), {
      target: { value: said },
    });
    fireEvent.click(screen.getByRole("button", { name: "말하기" }));
  };

  say("향료 빼 줘");
  await screen.findByRole("button", { name: "향료 빼기 조건 지우기" });
  expect(screen.queryByText("반영하지 못했어요:")).toBeNull();
  say("에센셜오일도 빼 줘");

  expect(await screen.findByText("반영하지 못했어요:")).toBeTruthy();
  expect(screen.getByText(/에센셜오일/)).toBeTruthy();
  // 앞에서 말한 조건을 들고 이어서 보낸다
  expect(sent.at(-1)).toMatchObject({
    conditions: { exclude: ["fragrances"] },
    said: "에센셜오일도 빼 줘",
  });
  expect((screen.getByLabelText("말로 찾기") as HTMLInputElement).value).toBe(
    "",
  );
});

test("추천 이유에 논문 제목과 링크를 붙이고, 차이가 없던 연구와 없는 논문도 알린다", async () => {
  const study: Item["research"][number]["studies"][number] = {
    title: "Urea cream in dry skin",
    url: "https://pubmed.ncbi.nlm.nih.gov/1/",
    authors: "Kim A 외 1명",
    journal: "Test J",
    year: 2020,
    outcome: "none",
    outcome_name: "차이를 찾지 못했어요",
    finding: "두 크림 사이에 차이가 없었어요.",
    amount: "10%",
    form: null,
    who: "피부가 건조한 사람",
    people: null,
    control: "성분을 뺀 크림",
    cautions: ["견줄 대상이 없는 연구예요."],
  };
  open(() =>
    answer({
      items: [
        item("수분 세럼", {
          research: [
            {
              name: "우레아",
              note: "농도와 제형은 이 상품과 다를 수 있어요.",
              studies: [
                study,
                {
                  ...study,
                  url: "https://pubmed.ncbi.nlm.nih.gov/2/",
                  outcome: "difference",
                },
              ],
            },
            { name: "스쿠알란", note: "스쿠알란 연구가 없어요", studies: [] },
          ],
        }),
      ],
    }),
  );

  // 접어 둔 채로도 차이가 없던 연구가 있다는 것이 보인다
  const summary = await screen.findByText(
    "우레아 연구 2편 · 차이를 찾지 못한 연구 1편",
  );
  expect(summary.tagName).toBe("SUMMARY");
  const [first] = within(
    screen.getByRole("list", { name: "우레아 연구", hidden: true }),
  ).getAllByRole("listitem", { hidden: true });
  const link = within(first!).getByText("Urea cream in dry skin");
  expect(link.getAttribute("href")).toBe("https://pubmed.ncbi.nlm.nih.gov/1/");
  expect(first!.textContent).toContain("두 크림 사이에 차이가 없었어요.");
  expect(first!.textContent).toContain("농도: 10% · 제형: 초록에 없음");
  expect(first!.textContent).toContain("견줄 대상이 없는 연구예요.");
  expect(
    screen.getByText("농도와 제형은 이 상품과 다를 수 있어요."),
  ).toBeTruthy();
  expect(screen.getByText("스쿠알란 연구가 없어요")).toBeTruthy();
});
