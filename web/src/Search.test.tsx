import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import type { Conditions, Product } from "./api/client";
import { Search, SearchBox } from "./Search";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const nothing: Conditions = {
  categories: [],
  kinds: [],
  colors: [],
  min_price: null,
  max_price: null,
  fits: [],
  patterns: [],
  lengths: [],
  materials: [],
  moods: [],
  text: "",
};

const jacket: Product = {
  id: "00000000-0000-4000-8000-000000000001",
  kind: "virtual_seller",
  gender: "unknown",
  name: "울 네이비 싱글 재킷",
  price: 90000,
  list_price: 90000,
  brand: "연습옷장",
  image_url: null,
  attributes: {
    category: "outer",
    color: { name: "navy", l: 20, a: 2, b: -18 },
    fit: null,
    pattern: null,
    length: null,
    materials: ["wool"],
    moods: ["formal"],
  },
  stock: 3,
};

const understood = {
  conditions: {
    ...nothing,
    kinds: ["jacket"],
    colors: ["navy"],
    max_price: 100000,
    moods: ["formal"],
    text: "면접",
  },
  ignored: [] as string[],
  sample: true,
  failed: false,
};

const said = "/search?q=" + encodeURIComponent("단정한 남색 재킷");

function renderAt(
  url: string,
  {
    read = () => Response.json(understood),
    items = [jacket],
    found = {},
    status = 200,
  }: {
    read?: () => Response;
    items?: Product[];
    found?: object;
    status?: number;
  } = {},
) {
  const reads: URLSearchParams[] = [];
  const finds: URLSearchParams[] = [];
  const at = { url: "" };
  vi.stubGlobal("fetch", async (request: Request) => {
    const { pathname, searchParams } = new URL(request.url);
    if (pathname === "/api/search/conditions") {
      reads.push(searchParams);
      return read();
    }
    if (pathname === "/api/search") {
      finds.push(searchParams);
      const body = {
        items,
        total: items.length,
        real_total: 0,
        capped: false,
        brands: ["연습옷장"],
        loose: false,
        ...found,
      };
      return Response.json(body, { status });
    }
    return Response.json(null, { status: 401 });
  });
  function Spy() {
    const location = useLocation();
    at.url = decodeURIComponent(location.pathname + location.search);
    return null;
  }
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retryDelay: 1 } } })
      }
    >
      <MemoryRouter initialEntries={[url]}>
        <SearchBox />
        <Routes>
          <Route path="/search" element={<Search />} />
          <Route path="*" element={null} />
        </Routes>
        <Spy />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { reads, finds, at };
}

const last = (finds: URLSearchParams[]) => finds.at(-1)?.toString();

test("검색창에 적은 말을 읽고, 읽은 조건을 칩으로 보여 주고, 그 조건으로 찾는다", async () => {
  const { reads, finds } = renderAt("/");
  const box = screen.getByRole("searchbox", { name: "검색" });
  fireEvent.change(box, { target: { value: " 단정한 남색 재킷 " } });
  fireEvent.click(screen.getByRole("button", { name: "찾기" }));

  expect(
    await screen.findByRole("heading", { name: "울 네이비 싱글 재킷" }),
  ).toBeTruthy();
  expect(reads.map((r) => r.get("q"))).toEqual(["단정한 남색 재킷"]);
  expect(last(finds)).toBe(
    new URLSearchParams([
      ["kinds", "jacket"],
      ["colors", "navy"],
      ["max_price", "100000"],
      ["moods", "formal"],
      ["text", "면접"],
      ["sort", "relevance"],
      ["offset", "0"],
    ]).toString(),
  );
  expect(
    screen
      .getAllByRole("button", { name: /빼기$/ })
      .map((b) => b.getAttribute("aria-label")),
  ).toEqual([
    "재킷 빼기",
    "남색 빼기",
    "단정한 빼기",
    "100,000원 이하 빼기",
    "단어 면접 빼기",
    null, // 품절 빼기
  ]);
  // 진짜 AI가 읽은 것처럼 보이지 않게 한다
  expect(screen.getByText("예시")).toBeTruthy();
  expect(screen.getByText(/아직 AI가 아니라/)).toBeTruthy();
  // '사진과 말로 찾기'는 만들지 않는다
  expect(screen.queryByText(/사진/)).toBeNull();
  expect(screen.queryByLabelText(/사진/)).toBeNull();
});

test("칩을 지우거나 고치면 고친 조건으로 다시 찾고, 말은 다시 읽지 않는다", async () => {
  const { reads, finds, at } = renderAt(said);
  fireEvent.click(await screen.findByRole("button", { name: "남색 빼기" }));
  await vi.waitFor(() => expect(last(finds)).not.toContain("colors"));

  fireEvent.change(screen.getByRole("combobox", { name: "종류 고치기" }), {
    target: { value: "coat" },
  });
  await vi.waitFor(() => expect(last(finds)).toContain("kinds=coat"));

  const limit = screen.getByRole("textbox", { name: "가격 이하 고치기" });
  fireEvent.change(limit, { target: { value: "150,000" } });
  fireEvent.blur(limit);
  await vi.waitFor(() => expect(last(finds)).toContain("max_price=150000"));

  expect(at.url).toBe(
    "/search?q=단정한+남색+재킷&edited=1&kinds=coat&moods=formal&max_price=150000&text=면접",
  );
  expect(reads).toHaveLength(1);
});

test("고친 조건은 주소만으로 되살아나고, 모르는 값은 버린다", async () => {
  const { reads, finds } = renderAt(
    `${said}&edited=1&kinds=coat&kinds=우주복&max_price=-3`,
  );
  await screen.findByRole("heading", { name: "울 네이비 싱글 재킷" });

  expect(last(finds)).toBe("kinds=coat&sort=relevance&offset=0");
  expect(reads).toHaveLength(0);
});

test.each([
  [
    "서버가 못 읽음",
    () =>
      Response.json({
        ...understood,
        failed: true,
        sample: false,
        conditions: { ...nothing, text: "단정한 남색 재킷" },
      }),
  ],
  ["요청이 실패함", () => Response.json({}, { status: 500 })],
])("조건을 읽지 못하면 말 그대로 찾고 그렇다고 알린다: %s", async (_, read) => {
  const { finds } = renderAt(said, { read });

  expect(await screen.findByText(/조건을 읽지 못해서/)).toBeTruthy();
  await screen.findByRole("heading", { name: "울 네이비 싱글 재킷" });
  expect(finds.at(-1)?.get("text")).toBe("단정한 남색 재킷");
  expect(screen.queryByText("예시")).toBeNull();
});

test("조건으로 쓰지 못한 말과 순서에만 쓴 단어를 알린다", async () => {
  renderAt(said, {
    read: () => Response.json({ ...understood, ignored: ["검정 말고"] }),
    found: { loose: true },
  });

  expect(await screen.findByText(/'검정 말고'/)).toBeTruthy();
  expect(
    await screen.findByText(/'면접'에 꼭 맞는 상품은 없어서/),
  ).toBeTruthy();
});

test("맞는 상품이 없으면 조건을 풀 수 있다", async () => {
  const { finds } = renderAt(`${said}&brand=연습옷장`, { items: [] });

  expect(await screen.findByText("찾는 상품이 없어요")).toBeTruthy();
  fireEvent.click(
    screen.getByRole("button", { name: "가격, 색, 브랜드 풀기" }),
  );
  await vi.waitFor(() =>
    expect(last(finds)).toBe(
      new URLSearchParams([
        ["kinds", "jacket"],
        ["moods", "formal"],
        ["text", "면접"],
        ["sort", "relevance"],
        ["offset", "0"],
      ]).toString(),
    ),
  );
});

test("검색 엔진이 꺼져 있으면 알리고 다시 찾을 수 있다", async () => {
  renderAt(said, { status: 503 });

  expect(await screen.findByText(/지금은 검색할 수 없어요/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "다시 찾기" })).toBeTruthy();
  expect(screen.queryByText("찾는 상품이 없어요")).toBeNull();
});
