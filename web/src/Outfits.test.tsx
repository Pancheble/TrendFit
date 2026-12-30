import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import type { Outfit } from "./api/client";
import { OutfitDetail } from "./Outfits";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const item = (
  id: string,
  name: string,
  sizes: [string, number][],
): Outfit["items"][number] => ({
  id,
  kind: "virtual_seller",
  gender: "unknown",
  name,
  price: 10000,
  list_price: null,
  brand: null,
  image_url: null,
  attributes: {
    category: "top",
    color: { name: "brown", l: 40, a: 10, b: 20 },
    fit: null,
    pattern: null,
    length: null,
    materials: [],
    moods: [],
  },
  stock: sizes.reduce((sum, [, stock]) => sum + stock, 0),
  sizes: sizes.map(([size, stock]) => ({ size, stock, measurements: null })),
});

const outfit: Outfit = {
  id: "o",
  name: "시험 코디",
  items: [
    item("a", "재킷", [
      ["M", 1],
      ["L", 0],
    ]),
    item("b", "니트", [["M", 0]]),
  ],
  total: 20000,
  available_total: 10000,
};

test("사이즈를 고른 뒤, 품절을 빼겠다고 해야 담는다", async () => {
  const sent: string[] = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/me")
      return Response.json({ id: "1", email: "a@example.com" });
    if (request.method === "POST") {
      sent.push(await request.text());
      return Response.json({
        groups: [],
        count: 1,
        list_total: 0,
        discount: 0,
        total: 0,
      });
    }
    return Response.json(pathname === "/api/outfits" ? [outfit] : []);
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/outfits/o"]}>
        <Routes>
          <Route path="/outfits/:id" element={<OutfitDetail />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  const button = await screen.findByRole("button", {
    name: "10,000원 한 번에 담기",
  });
  fireEvent.click(button);
  expect(screen.getByText("재킷의 사이즈를 먼저 골라 주세요")).toBeTruthy();

  fireEvent.change(screen.getByRole("combobox", { name: "재킷 사이즈" }), {
    target: { value: "M" },
  });
  fireEvent.click(button);
  expect(sent).toEqual([]);
  expect(
    screen
      .getByRole("link", { name: "니트 대신 비슷한 상품 보기" })
      .getAttribute("href"),
  ).toBe("/products?category=top&in_stock=true&color=brown");

  fireEvent.click(
    screen.getByRole("button", { name: "품절 빼고 10,000원 담기" }),
  );
  await vi.waitFor(() =>
    expect(sent).toEqual(['{"sizes":{"a":"M"},"skip_sold_out":true}']),
  );
});
