import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, expect, test, vi } from "vitest";
import { Account, Login } from "./Account";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const me = { id: "00000000-0000-4000-8000-000000000003", email: "a@b.com" };
const unauthorized = () =>
  Response.json({ detail: "로그인이 필요해요" }, { status: 401 });

function Here() {
  const { pathname, search } = useLocation();
  return <p>{`${pathname}${search} 화면`}</p>;
}

function open(path: string) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Account />
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="*" element={<Here />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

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
  open("/sale?sort=low");

  fireEvent.click(await screen.findByRole("link", { name: "로그인" }));
  fireEvent.change(screen.getByLabelText("이메일"), {
    target: { value: me.email },
  });
  fireEvent.change(screen.getByLabelText("비밀번호"), {
    target: { value: crypto.randomUUID() },
  });
  fireEvent.click(screen.getByRole("button", { name: "로그인하기" }));
  await vi.waitFor(() =>
    expect(screen.getByRole("alert").textContent).toBe("맞지 않아요"),
  );

  fireEvent.click(screen.getByRole("button", { name: "로그인하기" }));
  // 보던 화면으로 돌아온다
  expect(await screen.findByText("/sale?sort=low 화면")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "로그아웃" }));

  expect(await screen.findByRole("link", { name: "로그인" })).toBeTruthy();
  expect(screen.queryByText(me.email)).toBeNull();
});

test("가입하면 스타일 프로필을 권하고, 나중에 하면 보던 화면으로 간다", async () => {
  let loggedIn = false;
  vi.stubGlobal("fetch", async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/me")
      return loggedIn ? Response.json(me) : unauthorized();
    expect(path).toBe("/api/signup");
    loggedIn = true;
    return Response.json(me, { status: 201 });
  });
  open("/ranking");
  fireEvent.click(await screen.findByRole("link", { name: "로그인" }));
  fireEvent.click(screen.getByRole("button", { name: "회원가입" }));
  fireEvent.change(screen.getByLabelText("이메일"), {
    target: { value: me.email },
  });
  fireEvent.change(screen.getByLabelText("비밀번호"), {
    target: { value: crypto.randomUUID() },
  });
  fireEvent.click(screen.getByRole("button", { name: "가입하기" }));

  expect(await screen.findByText("가입했어요")).toBeTruthy();
  fireEvent.click(screen.getByRole("link", { name: "나중에 할게요" }));
  expect(await screen.findByText("/ranking 화면")).toBeTruthy();
});
