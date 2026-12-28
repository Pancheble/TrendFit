import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, type Person, type TryonSetup } from "./api/client";
import { faceLabels } from "./labels";
import { reason } from "./TryOn";

const MAX_UPLOAD = 10 * 1024 * 1024; // 서버와 같은 한도

const chip =
  "h-11 flex-none rounded-full border border-neutral-300 px-4 text-sm aria-pressed:border-neutral-900 aria-pressed:bg-neutral-900 aria-pressed:font-bold aria-pressed:text-white";
const solid =
  "h-13 rounded-lg bg-neutral-900 px-4 font-bold text-white disabled:bg-neutral-400";
const outline =
  "h-11 rounded-lg border border-neutral-300 px-4 text-sm font-bold disabled:text-neutral-400";
const card = "flex flex-col gap-3 rounded-lg border border-neutral-200 p-4";
const note = "text-sm break-keep text-neutral-600";

export function useSetup(userId: string | undefined) {
  return useQuery({
    queryKey: ["tryon-setup", userId],
    enabled: userId !== undefined,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/me/tryon-setup");
      if (!data) throw reason(error, "내 정보를 불러오지 못했어요");
      return data;
    },
  });
}

type Kind = TryonSetup["consents"][number]["kind"];

export const consentOf = (setup: TryonSetup, kind: Kind) =>
  setup.consents.find((c) => c.kind === kind)!;

export async function agree(setup: TryonSetup, kind: Kind) {
  const { version, agreed } = consentOf(setup, kind);
  if (agreed) return;
  const { response, error } = await api.POST("/api/me/consents", {
    body: { kind, version },
  });
  if (!response.ok) throw reason(error, "동의를 저장하지 못했어요");
}

/** 본문이 곧 파일이다. 파일 이름은 보내지 않는다 */
export async function sendPhoto(
  method: "PUT" | "POST",
  path: string,
  file: File,
) {
  if (file.size > MAX_UPLOAD) throw new Error("사진은 10MB까지 올릴 수 있어요");
  const response = await fetch(
    new Request(new URL(path, window.location.origin), { method, body: file }),
  );
  if (!response.ok)
    throw reason(
      await response.json().catch(() => null),
      "사진을 올리지 못했어요",
    );
  return response;
}

export function Consent({
  setup,
  kind,
  checked,
  onChange,
}: {
  setup: TryonSetup;
  kind: Kind;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  const { text } = consentOf(setup, kind);
  return (
    <>
      <p className={note}>{text}</p>
      <label className="flex min-h-11 items-center gap-2 text-sm font-bold">
        <input
          type="checkbox"
          className="size-5"
          checked={checked}
          onChange={(event) => onChange(event.target.checked)}
        />
        동의해요
      </label>
    </>
  );
}

/** 입어 보기를 처음 열 때와 동의 문구가 바뀌었을 때 받는다. 스타일 프로필에서는 고친다 */
export function BodyForm({
  setup,
  title,
  submitLabel = "저장하고 시작하기",
}: {
  setup: TryonSetup;
  title?: string;
  submitLabel?: string;
}) {
  const client = useQueryClient();
  const [ok, setOk] = useState(consentOf(setup, "body").agreed);
  const save = useMutation({
    mutationFn: async (body: {
      height_cm: number;
      weight_kg: number;
      shoe_mm: number;
    }) => {
      await agree(setup, "body");
      const { data, error } = await api.PUT("/api/me/body-profile", { body });
      if (!data) throw reason(error, "입력한 숫자를 확인해 주세요");
    },
    onSuccess: () => client.invalidateQueries(),
  });
  // 동의하지 않아도 저장한 치수는 지울 수 있어야 한다
  const forget = useMutation({
    mutationFn: async () => {
      const { response } = await api.DELETE("/api/me/measurements");
      if (!response.ok) throw new Error("지우지 못했어요. 다시 해 주세요");
    },
    onSuccess: () => client.resetQueries({ queryKey: ["measurements"] }),
    onSettled: () => client.invalidateQueries({ queryKey: ["tryon-setup"] }),
  });

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    save.mutate({
      height_cm: Number(form.get("height")),
      weight_kg: Number(form.get("weight")),
      shoe_mm: Number(form.get("shoe")),
    });
  }

  return (
    <form
      // 지우면 채워 둔 값도 비운다
      key={setup.body ? "saved" : "empty"}
      aria-label={title ?? "내 치수"}
      className={`${card} max-w-md`}
      onSubmit={onSubmit}
    >
      <h2 className="text-lg font-bold">
        {title ??
          (setup.body ? "다시 동의해 주세요" : "처음 한 번만 알려 주세요")}
      </h2>
      {(
        [
          ["height", "height_cm", "키 (cm)", 100, 250, 0.1],
          ["weight", "weight_kg", "몸무게 (kg)", 25, 300, 0.1],
          ["shoe", "shoe_mm", "신발 사이즈 (mm)", 200, 330, 1],
        ] as const
      ).map(([name, key, label, min, max, step]) => (
        <label key={name} className="flex flex-col gap-1 text-sm font-bold">
          {label}
          <input
            name={name}
            type="number"
            inputMode="decimal"
            required
            defaultValue={setup.body?.[key]}
            min={min}
            max={max}
            step={step}
            className="h-11 rounded-lg border border-neutral-300 px-3 text-base font-normal"
          />
        </label>
      ))}
      <Consent setup={setup} kind="body" checked={ok} onChange={setOk} />
      {save.isError && <p role="alert">{save.error.message}</p>}
      <button type="submit" className={solid} disabled={!ok || save.isPending}>
        {submitLabel}
      </button>
      {setup.body && (
        <button
          type="button"
          className="min-h-11 self-start text-sm underline disabled:text-neutral-400"
          disabled={forget.isPending}
          onClick={() => forget.mutate()}
        >
          저장한 치수 지우기
        </button>
      )}
      {forget.isError && <p role="alert">{forget.error.message}</p>}
    </form>
  );
}

type Act =
  | { kind: "choose"; person: Person }
  | { kind: "upload"; file: File }
  | { kind: "delete" }
  | { kind: "forget" };

/** 내 사진과 가상 얼굴. 고르면 지금 모습을 다시 만든다 */
export function PersonPicker({
  setup,
  queryKey,
  id,
}: {
  setup: TryonSetup;
  queryKey: unknown[];
  id: string;
}) {
  const client = useQueryClient();
  const { person } = setup;
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState(
    person && person !== "photo" ? "face" : "photo",
  );
  const [ok, setOk] = useState(consentOf(setup, "photo").agreed);

  async function choose(next: Person) {
    const { data, error } = await api.PUT("/api/tryons/{tryon_id}/person", {
      params: { path: { tryon_id: id } },
      body: { person: next },
    });
    if (!data) throw reason(error, "바꾸지 못했어요. 다시 해 주세요");
    await client.cancelQueries({ queryKey });
    client.setQueryData(queryKey, data);
    setOpen(false);
  }

  const act = useMutation({
    mutationFn: async (to: Act) => {
      if (to.kind === "choose") return choose(to.person);
      if (to.kind === "upload") {
        await agree(setup, "photo");
        await sendPhoto("PUT", "/api/me/photo", to.file);
        return choose("photo");
      }
      const { response } = await api.DELETE(
        to.kind === "delete" ? "/api/me/photo" : "/api/me/measurements",
      );
      if (!response.ok) throw new Error("지우지 못했어요. 다시 해 주세요");
      // 지운 것이 화면에 남지 않게 버린다
      client.removeQueries({ queryKey: ["measurements"] });
    },
    onSettled: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: ["tryon-setup"] }),
        client.invalidateQueries({ queryKey: ["tryon"] }),
      ]),
  });
  const busy = act.isPending;
  const shown = open || !person;
  const until = setup.photo_expires_at;

  return (
    <section aria-label="입어 볼 모습" className="flex flex-col gap-3">
      <div className="flex gap-2">
        {(
          [
            ["photo", "내 사진"],
            ["face", "가상 얼굴"],
          ] as const
        ).map(([value, name]) => (
          <button
            key={value}
            type="button"
            aria-pressed={tab === value}
            aria-expanded={shown && tab === value}
            className={chip}
            onClick={() => {
              setOpen(!(shown && tab === value));
              setTab(value);
            }}
          >
            {name}
          </button>
        ))}
      </div>
      {!person && (
        <p className={note}>
          내 사진을 올리거나 가상 얼굴을 고르면 입어 볼 수 있어요
        </p>
      )}
      {shown && (
        <div className={`${card} max-w-md`}>
          {tab === "face" ? (
            <div className="flex gap-3">
              {Object.entries(faceLabels).map(([value, name]) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={person === value}
                  disabled={busy}
                  className="group flex w-24 flex-col items-center gap-1 text-[13px] aria-pressed:font-bold"
                  onClick={() =>
                    act.mutate({ kind: "choose", person: value as Person })
                  }
                >
                  <img
                    src={`/api/faces/${value}.svg`}
                    alt=""
                    className="aspect-[4/5] w-full rounded-lg border-2 border-transparent group-aria-pressed:border-neutral-900"
                  />
                  {name}
                </button>
              ))}
            </div>
          ) : (
            <>
              {until && (
                <div className="flex gap-3">
                  <img
                    // 새로 올리면 주소가 바뀌어 다시 불러온다
                    src={`/api/me/photo?until=${encodeURIComponent(until)}`}
                    alt="내가 올린 사진"
                    className="h-32 w-24 flex-none rounded-md bg-[#e6e9ee] object-cover"
                  />
                  <div className="flex flex-col items-start gap-2">
                    <p className={note}>
                      {new Date(until).toLocaleDateString("ko-KR")}에 자동으로
                      지워요
                    </p>
                    <button
                      type="button"
                      className={outline}
                      disabled={busy}
                      onClick={() =>
                        act.mutate({ kind: "choose", person: "photo" })
                      }
                    >
                      이 사진으로 입어 보기
                    </button>
                    <button
                      type="button"
                      className={outline}
                      disabled={busy}
                      onClick={() => act.mutate({ kind: "delete" })}
                    >
                      바로 지우기
                    </button>
                  </div>
                </div>
              )}
              <p className={note}>
                전신 사진이나 얼굴 사진 한 장이면 돼요. 얼굴 사진만으로는 실제
                체형을 정확히 알 수 없어요.
              </p>
              <Consent
                setup={setup}
                kind="photo"
                checked={ok}
                onChange={setOk}
              />
              <label className="flex flex-col gap-1 text-sm font-bold">
                {until ? "다른 사진으로 바꾸기" : "사진 올리기"}
                <input
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  disabled={!ok || busy}
                  className="text-sm font-normal file:mr-3 file:h-11 file:rounded-lg file:border file:border-neutral-300 file:bg-white file:px-4 file:font-bold disabled:text-neutral-400"
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    // 같은 파일을 다시 골라도 올라가게 비운다
                    event.target.value = "";
                    if (file) act.mutate({ kind: "upload", file });
                  }}
                />
              </label>
            </>
          )}
          <button
            type="button"
            className="min-h-11 self-start text-sm underline disabled:text-neutral-400"
            disabled={busy}
            onClick={() => act.mutate({ kind: "forget" })}
          >
            키·몸무게·신발 사이즈 등 내 치수 지우기
          </button>
        </div>
      )}
      {busy && <p role="status">처리하는 중이에요</p>}
      {act.isError && (
        <p role="alert" className="text-sm text-[#c81e5b]">
          {act.error.message}
        </p>
      )}
    </section>
  );
}
