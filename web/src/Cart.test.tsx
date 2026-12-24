import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import type { Cart as CartData, CartLine } from "./api/client";
import { Cart } from "./Cart";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const line: CartLine = {
  product_id: "00000000-0000-4000-8000-000000000004",
  size: "M",
  quantity: 3,
  selected: true,
  name: "울 재킷",
  brand: "연습옷장",
  image_url: null,
  price: 80000,
  stock: 1,
  status: "short",
  amount: 240000,
};
const cart: CartData = {
  groups: [
    {
      seller_name: "연습옷장",
      total: 0,
      items: [
        line,
        { ...line, size: "L", quantity: 1, stock: 0, status: "sold_out" },
      ],
    },
  ],
  count: 0,
  list_total: 0,
  discount: 0,
  total: 0,
};

test("품절은 고를 수 없고, 재고보다 많으면 남은 수량으로 줄인다", async () => {
  const sent: string[] = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const url = new URL(request.url);
    if (url.pathname === "/api/me")
      return Response.json({ id: "1", email: "a@example.com" });
    if (request.method === "PATCH")
      sent.push(`${url.search} ${await request.text()}`);
    return Response.json(cart);
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Cart />
      </MemoryRouter>
    </QueryClientProvider>,
  );

  const soldOut = await screen.findByRole("checkbox", {
    name: "울 재킷 L 고르기",
  });
  expect((soldOut as HTMLInputElement).disabled).toBe(true);
  expect((soldOut as HTMLInputElement).checked).toBe(false);
  expect(screen.getByText("품절 · 합계에서 뺐어요")).toBeTruthy();

  fireEvent.click(screen.getAllByRole("button", { name: "수량 줄이기" })[0]!);
  await vi.waitFor(() => expect(sent).toEqual(['?size=M {"quantity":1}']));
});
