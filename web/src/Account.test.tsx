import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { Account } from "./Account";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const me = { id: "00000000-0000-4000-8000-000000000003", email: "a@b.com" };
const unauthorized = () =>
  Response.json({ detail: "로그인이 필요해요" }, { status: 401 });

test("틀리면 서버의 이유를 보이고, 맞으면 로그인한 뒤 로그아웃할 수 있다", async () => {
  let loggedIn = false;
  let tries = 0;
  vi.stubGlobal("fetch", async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/me")
      return loggedIn ? Response.json(me) : unauthorized();
    if (path === "/api/logout") {
      loggedIn = false;
      return new Response(null, { status: 204 });
    }
    if (tries++ === 0)
      return Response.json({ detail: "맞지 않아요" }, { status: 401 });
    loggedIn = true;
    return Response.json(me);
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Account />
    </QueryClientProvider>,
  );

  fireEvent.click(await screen.findByRole("button", { name: "로그인" }));
  fireEvent.change(screen.getByLabelText("이메일"), {
    target: { value: me.email },
  });
  fireEvent.change(screen.getByLabelText("비밀번호"), {
    target: { value: crypto.randomUUID() },
  });
  fireEvent.click(screen.getByRole("button", { name: "로그인하기" }));
  expect((await screen.findByRole("alert")).textContent).toBe("맞지 않아요");

  fireEvent.click(screen.getByRole("button", { name: "로그인하기" }));
  fireEvent.click(await screen.findByRole("button", { name: "로그아웃" }));

  expect(await screen.findByRole("button", { name: "로그인" })).toBeTruthy();
  expect(screen.queryByText(me.email)).toBeNull();
});
