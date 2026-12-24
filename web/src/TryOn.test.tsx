import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import type { Tryon } from "./api/client";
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
  locked,
});

const base: Tryon = {
  id: "t",
  outfit_id: "o",
  slots: [slot("bottom", true), slot("hair"), slot("lip")],
  image: { url: "/now", sample: true },
  image_pending: false,
  candidate: null,
};

function open(first: Tryon, answer: (path: string, body: unknown) => Tryon) {
  vi.stubGlobal("fetch", async (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/me")
      return Response.json({ id: "1", email: "a@example.com" });
    if (pathname === "/api/products")
      return Response.json({ items: [], total: 0, brands: [] });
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
    { job_id: expect.any(String), slot: "hair", value: "bob" },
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
