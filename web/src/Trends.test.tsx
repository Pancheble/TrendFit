import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemoryRouter } from "react-router";
import { Trends } from "./Trends";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// 시험에만 쓰는 만든 값이다
const trend = (keyword: string, type: string) => ({
  keyword,
  type,
  score: 50,
  reason: `${keyword} 이유`,
  year_on_year: 38,
  week: "2026-12-14",
  judged_at: "2026-12-28T00:00:00Z",
  products: [],
});

function renderWith(items: object[], judged_at: string | null) {
  const graphs: string[] = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const url = new URL(request.url);
    if (url.pathname === "/api/trends")
      return Response.json({ items, judged_at });
    if (url.pathname.endsWith("/graph")) {
      graphs.push(url.pathname);
      return Response.json(
        { detail: "오늘은 그래프를 더 보여 드릴 수 없어요" },
        { status: 503 },
      );
    }
    return Response.json(null, { status: 401 });
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Trends />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return graphs;
}

test("판정하기 전에는 키워드 없이 판정 전이라고 알린다", async () => {
  renderWith([], null);

  expect(
    await screen.findByText("아직 트렌드를 판정하기 전이에요"),
  ).toBeTruthy();
  expect(screen.queryByText(/기준/)).toBeNull();
});

test("시즌은 따로 보고, 그래프는 눌렀을 때만 한 번 부른다", async () => {
  const graphs = renderWith(
    [trend("가죽 재킷", "steady"), trend("롱코트", "season")],
    "2026-12-28T00:00:00Z",
  );

  expect(await screen.findByText("가죽 재킷 이유")).toBeTruthy();
  expect(screen.getByText(/하루 한 번 판정해요/)).toBeTruthy();
  expect(screen.queryByText("롱코트")).toBeNull();
  expect(graphs).toEqual([]);

  fireEvent.click(screen.getByRole("button", { name: /꾸준히 유행/ }));

  expect(
    await screen.findByText("오늘은 그래프를 더 보여 드릴 수 없어요"),
  ).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "매년 이맘때" }));
  expect(screen.getByText("롱코트 이유")).toBeTruthy();
  // 못 받은 그래프를 탭을 오간다고 다시 부르지 않는다
  fireEvent.click(screen.getByRole("button", { name: "올해 뜨는 것" }));
  expect(screen.getByRole("button", { name: "다시 불러오기" })).toBeTruthy();
  expect(graphs).toHaveLength(1);
});

test("올해 뜨는 것이 없으면 매년 이맘때를 먼저 보인다", async () => {
  renderWith([trend("롱코트", "season")], "2026-12-28T00:00:00Z");

  expect(await screen.findByText("롱코트 이유")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "올해 뜨는 것" }));
  expect(screen.getByText("지금은 올해 뜨는 것이 없어요")).toBeTruthy();
});
