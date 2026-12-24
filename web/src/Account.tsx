import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, type Me } from "./api/client";

export async function fetchMe(): Promise<Me | null> {
  const { data, response } = await api.GET("/api/me");
  if (data) return data;
  if (response.status === 401) return null;
  throw new Error("로그인 상태를 확인하지 못했어요");
}

// 로그인 시안이 확정되기 전의 최소 화면
export function Account() {
  const client = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const [open, setOpen] = useState(false);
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

  return (
    <div className="flex flex-col items-end pb-1 text-sm">
      {me.data ? (
        <p className="flex items-center gap-3">
          <span className="hidden md:inline">{me.data.email}</span>
          <button
            type="button"
            className={buttonStyle}
            disabled={logout.isPending}
            onClick={() => logout.mutate()}
          >
            로그아웃
          </button>
        </p>
      ) : (
        <button
          type="button"
          className={buttonStyle}
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          로그인
        </button>
      )}
      {logout.isError && <p role="alert">로그아웃하지 못했어요.</p>}
      {open && !me.data && <LoginForm onDone={() => setOpen(false)} />}
    </div>
  );
}

const buttonStyle =
  "rounded border border-neutral-400 px-2 py-1.5 whitespace-nowrap md:px-3";
const inputStyle = "mt-1 w-full rounded border border-neutral-400 px-2 py-1.5";

function LoginForm({ onDone }: { onDone: () => void }) {
  const client = useQueryClient();
  const [signup, setSignup] = useState(false);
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
    onSuccess: (me) => {
      client.setQueryData(["me"], me);
      onDone();
    },
  });

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    submit.mutate({
      email: String(form.get("email")),
      password: String(form.get("password")),
    });
  }

  return (
    <form
      aria-label={signup ? "가입" : "로그인"}
      className="mt-3 w-full max-w-xs space-y-3"
      onSubmit={onSubmit}
    >
      <label className="block">
        이메일
        <input
          className={inputStyle}
          name="email"
          type="email"
          autoComplete="email"
          required
          maxLength={254}
        />
      </label>
      <label className="block">
        {signup ? "비밀번호 (8자 이상)" : "비밀번호"}
        <input
          className={inputStyle}
          name="password"
          type="password"
          autoComplete={signup ? "new-password" : "current-password"}
          required
          minLength={signup ? 8 : undefined}
          maxLength={128}
        />
      </label>
      {submit.isError && <p role="alert">{submit.error.message}</p>}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          className="whitespace-nowrap underline"
          onClick={() => {
            setSignup(!signup);
            submit.reset();
          }}
        >
          {signup ? "이미 계정이 있어요" : "처음이에요"}
        </button>
        <button
          type="submit"
          className={buttonStyle}
          disabled={submit.isPending}
        >
          {signup ? "가입하기" : "로그인하기"}
        </button>
      </div>
    </form>
  );
}
