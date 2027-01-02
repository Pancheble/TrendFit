import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { MemoryRouter } from "react-router";
import { NewArrivals } from "./NewArrivals";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("브랜드마다 한 줄을 보인다", async () => {
  vi.stubGlobal("fetch", async (request: Request) => {
    if (new URL(request.url).pathname !== "/api/products/new-by-brand")
      return Response.json({ detail: "" }, { status: 401 });
    return Response.json({
      groups: [{ brand: "테스터랩", items: [] }],
      next_offset: null,
    });
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <NewArrivals />
      </MemoryRouter>
    </QueryClientProvider>,
  );

  expect(
    await screen.findByRole("heading", { name: "테스터랩 신상" }),
  ).toBeTruthy();
});
