import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation } from "react-router";
import { api, type Me } from "./api/client";

export async function fetchMe(): Promise<Me | null> {
  const { data, response } = await api.GET("/api/me");
  if (data) return data;
  if (response.status === 401) return null;
  throw new Error("로그인 상태를 확인하지 못했어요");
}

/** 머리글의 로그인 링크와 로그아웃. */
export function Account() {
  const client = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const location = useLocation();
  const logout = useMutation({
    mutationFn: async () => {
      const { response } = await api.POST("/api/logout");
      if (!response.ok) throw new Error();
    },
    // 앞사람의 정보가 화면에 남지 않게 모두 버리고 다시 불러온다
    onSuccess: () => client.resetQueries(),
  });

  // 상태를 모르면 아무것도 보이지 않는다. 상품은 그대로 볼 수 있다
  if (me.data === undefined) return null;

  // 로그인하고 돌아올 곳은 주소가 아니라 기록(state)에 담는다. 바깥에서 정할 수 없다
  const from =
    location.pathname === "/login"
      ? location.state?.from
      : location.pathname + location.search;

  return (
    <div className="flex flex-col items-end pb-1 text-sm">
      {me.data ? (
        <p className="flex items-center gap-3">
          <span className="hidden md:inline">{me.data.email}</span>
          <button
            type="button"
            className={headerButton}
            disabled={logout.isPending}
            onClick={() => logout.mutate()}
          >
            로그아웃
          </button>
        </p>
      ) : (
        <Link to="/login" state={{ from }} className={headerButton}>
          로그인
        </Link>
      )}
      {logout.isError && <p role="alert">로그아웃하지 못했어요.</p>}
    </div>
  );
}

const headerButton =
  "rounded border border-neutral-400 px-2 py-1.5 whitespace-nowrap md:px-3";
const inputStyle =
  "h-12 w-full rounded-lg border border-neutral-300 px-3.5 text-[15px] font-normal";
const primary =
  "flex h-14 w-full items-center justify-center rounded-lg bg-neutral-900 text-base font-bold text-white disabled:bg-neutral-400";
const pageStyle =
  "mx-auto flex w-full max-w-[452px] flex-col gap-4.5 px-4 py-10 md:py-14";
const titleStyle =
  "text-center text-[28px] font-extrabold tracking-tight break-keep";

/** 로그인과 가입 화면. 끝나면 보던 화면으로 돌아간다. */
export function Login() {
  const client = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const from: string = useLocation().state?.from ?? "/";
  const [signup, setSignup] = useState(false);
  const [welcome, setWelcome] = useState(false);
  const submit = useMutation({
    mutationFn: async (body: { email: string; password: string }) => {
      const { data, error } = await api.POST(
        signup ? "/api/signup" : "/api/login",
        { body },
      );
      if (data) return data;
      const detail = error?.detail;
      throw new Error(
        typeof detail === "string" ? detail : "입력한 내용을 확인해 주세요",
      );
    },
    onSuccess: (data) => {
      setWelcome(signup);
      client.setQueryData(["me"], data);
    },
  });

  if (welcome)
    return (
      <main className={pageStyle}>
        <h1
          ref={(el) => el?.focus()}
          tabIndex={-1}
          className={`${titleStyle} outline-none`}
        >
          가입했어요
        </h1>
        <p className="text-center text-sm break-keep text-neutral-600">
          스타일 프로필에서 내 취향을 보고 바로잡을 수 있어요
        </p>
        <Link to="/profile" className={primary}>
          스타일 프로필 보기
        </Link>
        <Link
          to={from}
          replace
          className="flex h-13 items-center justify-center rounded-lg border border-neutral-300 font-bold"
        >
          나중에 할게요
        </Link>
      </main>
    );
  if (me.data) return <Navigate to={from} replace />;

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    submit.mutate({
      email: String(form.get("email")),
      password: String(form.get("password")),
    });
  }

  return (
    <main className={pageStyle}>
      <h1 className={titleStyle}>
        내 스타일을
        <br />
        이어 가세요
      </h1>
      <div className="flex border-b border-neutral-200">
        {[false, true].map((tab) => (
          <button
            key={String(tab)}
            type="button"
            aria-pressed={signup === tab}
            className="h-13 flex-1 border-b-2 border-transparent text-base text-neutral-600 aria-pressed:border-neutral-900 aria-pressed:font-bold aria-pressed:text-neutral-900"
            onClick={() => {
              setSignup(tab);
              submit.reset();
            }}
          >
            {tab ? "회원가입" : "로그인"}
          </button>
        ))}
      </div>
      <form
        aria-label={signup ? "가입" : "로그인"}
        className="flex flex-col gap-4.5"
        onSubmit={onSubmit}
      >
        <label className="flex flex-col gap-1.5 text-sm font-semibold">
          이메일
          <input
            className={inputStyle}
            name="email"
            type="email"
            placeholder="you@example.com"
            autoComplete="email"
            required
            maxLength={254}
          />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-semibold">
          비밀번호
          <input
            className={inputStyle}
            name="password"
            type="password"
            placeholder={signup ? "8자 이상" : undefined}
            autoComplete={signup ? "new-password" : "current-password"}
            required
            minLength={signup ? 8 : undefined}
            maxLength={128}
          />
        </label>
        <p
          role="alert"
          className="min-h-5 text-sm font-semibold text-[#c81e5b]"
        >
          {submit.error?.message}
        </p>
        <button type="submit" className={primary} disabled={submit.isPending}>
          {signup ? "가입하기" : "로그인하기"}
        </button>
      </form>
    </main>
  );
}
