import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemoryRouter } from "react-router";
import { Ranking } from "./Ranking";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderWith(ranked_at: string | null) {
  vi.stubGlobal("fetch", async () =>
    Response.json({ items: [], total: 0, brands: [], ranked_at }),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/ranking"]}>
        <Ranking />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

test("배치가 돌기 전에는 시각 없이 만들기 전이라고 알린다", async () => {
  renderWith(null);

  expect(await screen.findByText("아직 랭킹을 만들기 전이에요")).toBeTruthy();
  expect(screen.queryByText(/기준/)).toBeNull();
});

test("기록이 없어도 갱신 시각은 보인다", async () => {
  renderWith("2026-12-24T06:00:00Z");

  expect(
    await screen.findByText("아직 순위를 매길 기록이 없어요"),
  ).toBeTruthy();
  expect(screen.getByText(/1시간마다 갱신/)).toBeTruthy();
  expect(document.body.textContent).not.toContain("실시간");
});
