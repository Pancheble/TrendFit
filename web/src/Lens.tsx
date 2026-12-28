// 렌즈: 내 옷을 찍어 입어 보기의 칸에 넣는다. 비슷한 상품을 찾는 기능이 아니다
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import {
  api,
  type Clothing,
  type LensReading,
  type TryonSetup,
} from "./api/client";
import { colorLabels, slotLabels } from "./labels";
import { reason } from "./TryOn";
import { agree, Consent, consentOf, sendPhoto } from "./TryOnPerson";

type ClothingSlot = Clothing["slot"];
type Color = Clothing["color"];

const slots: ClothingSlot[] = [
  "outer",
  "top",
  "bottom",
  "dress",
  "shoes",
  "bag",
];
const solid =
  "h-13 rounded-lg bg-neutral-900 px-4 font-bold text-white disabled:bg-neutral-400";
const outline =
  "h-11 rounded-lg border border-neutral-300 bg-white px-4 text-sm font-bold disabled:text-neutral-400";
const note = "text-sm break-keep text-neutral-600";
const field =
  "h-11 rounded-lg border border-neutral-300 bg-white px-2 text-base font-normal";

export const clothingName = ({
  slot,
  color,
}: Pick<Clothing, "slot" | "color">) =>
  `${color ? `${colorLabels[color]} ` : ""}${slotLabels[slot]}`;

export function Lens({
  setup,
  worn,
  locked,
  disabled,
  onWear,
  onRemoved,
}: {
  setup: TryonSetup;
  /** 지금 입고 있는 내 옷 */
  worn: string[];
  locked: string[];
  disabled: boolean;
  onWear: (mine: Clothing) => void;
  onRemoved: (id: string) => void;
}) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [ok, setOk] = useState(consentOf(setup, "photo").agreed);
  const [shot, setShot] = useState<{ file: File; reading: LensReading }>();
  const clothes = useQuery({
    queryKey: ["clothes"],
    enabled: open,
    staleTime: 0,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/me/clothes");
      if (!data) throw reason(error, "내 옷을 불러오지 못했어요");
      return data;
    },
  });

  const read = useMutation({
    mutationFn: async (file: File) => {
      await agree(setup, "photo");
      const response = await sendPhoto("POST", "/api/me/clothes/read", file);
      setShot({ file, reading: (await response.json()) as LensReading });
    },
    onSettled: () => client.invalidateQueries({ queryKey: ["tryon-setup"] }),
  });
  const add = useMutation({
    mutationFn: async (to: {
      file: File;
      slot: ClothingSlot;
      color: Color;
    }) => {
      const query = new URLSearchParams({ slot: to.slot });
      if (to.color) query.set("color", to.color);
      const response = await sendPhoto(
        "POST",
        `/api/me/clothes?${query}`,
        to.file,
      );
      return (await response.json()) as Clothing;
    },
    onSuccess: (mine) => {
      setShot(undefined);
      onWear(mine);
    },
    onSettled: () => client.invalidateQueries({ queryKey: ["clothes"] }),
  });
  const remove = useMutation({
    mutationFn: async (id: string) => {
      const { response } = await api.DELETE("/api/me/clothes/{clothing_id}", {
        params: { path: { clothing_id: id } },
      });
      if (!response.ok) throw new Error("지우지 못했어요. 다시 해 주세요");
    },
    onSuccess: (_, id) => onRemoved(id),
    onSettled: () => client.invalidateQueries({ queryKey: ["clothes"] }),
  });
  const busy = disabled || read.isPending || add.isPending || remove.isPending;
  const failed = [read, add, remove].find((m) => m.isError)?.error;

  function pick(file: File) {
    add.reset();
    remove.reset();
    read.mutate(file);
  }

  return (
    <section aria-label="렌즈" className="flex flex-col gap-3">
      <button
        type="button"
        aria-expanded={open}
        className={`${outline} self-start`}
        onClick={() => setOpen(!open)}
      >
        렌즈로 내 옷 넣기
      </button>
      {open && (
        <div className="flex flex-col gap-3 rounded-lg border border-neutral-200 p-4">
          {shot ? (
            <Confirm
              file={shot.file}
              reading={shot.reading}
              locked={locked}
              disabled={busy}
              onAgain={() => setShot(undefined)}
              onDone={(slot, color) => {
                read.reset();
                remove.reset();
                add.mutate({ file: shot.file, slot, color });
              }}
            />
          ) : (
            <>
              <p className={note}>
                내 옷 한 벌이 잘 보이게 찍어 주세요. 비슷한 상품을 찾지 않고 그
                옷을 칸에 넣어요.
              </p>
              <Consent
                setup={setup}
                kind="photo"
                checked={ok}
                onChange={setOk}
              />
              <div className="flex flex-wrap gap-2">
                <PhotoInput
                  label="사진 찍기"
                  camera
                  disabled={!ok || busy}
                  onPick={pick}
                />
                <PhotoInput
                  label="사진 올리기"
                  disabled={!ok || busy}
                  onPick={pick}
                />
              </div>
            </>
          )}
          {read.isPending && <p role="status">옷을 알아보는 중이에요</p>}
          {add.isPending && <p role="status">내 옷을 넣는 중이에요</p>}
          {(failed ?? clothes.error) && (
            <p role="alert" className="text-sm text-[#c81e5b]">
              {(failed ?? clothes.error)?.message}
            </p>
          )}
          {!!clothes.data?.length && (
            <>
              <h3 className="text-[15px] font-bold">
                내 옷 {clothes.data.length}벌
              </h3>
              <ul aria-label="내 옷" className="flex flex-col">
                {clothes.data.map((mine) => {
                  const name = clothingName(mine);
                  const on = worn.includes(mine.id);
                  return (
                    <li
                      key={mine.id}
                      className="flex flex-wrap items-center gap-3 border-t border-neutral-200 py-2.5"
                    >
                      <img
                        src={mine.photo_url}
                        alt=""
                        className="h-18 w-15 flex-none rounded-md bg-[#e6e9ee] object-cover"
                      />
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-bold">{name}</p>
                        <p className="text-[13px] break-keep text-neutral-600">
                          {new Date(mine.expires_at).toLocaleDateString(
                            "ko-KR",
                          )}
                          에 자동으로 지워요
                        </p>
                      </div>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          aria-label={`${name} 넣기`}
                          className={outline}
                          disabled={busy || on || locked.includes(mine.slot)}
                          onClick={() => onWear(mine)}
                        >
                          {on ? "입고 있어요" : "넣기"}
                        </button>
                        <button
                          type="button"
                          aria-label={`${name} 지우기`}
                          className={outline}
                          disabled={busy}
                          onClick={() => {
                            read.reset();
                            add.reset();
                            remove.mutate(mine.id);
                          }}
                        >
                          지우기
                        </button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </>
          )}
        </div>
      )}
    </section>
  );
}

function PhotoInput({
  label,
  camera,
  disabled,
  onPick,
}: {
  label: string;
  camera?: boolean;
  disabled: boolean;
  onPick: (file: File) => void;
}) {
  return (
    <label
      className={`flex h-11 items-center rounded-lg border border-neutral-300 px-4 text-sm font-bold focus-within:outline-2 ${disabled ? "text-neutral-400" : "cursor-pointer"}`}
    >
      {label}
      <input
        type="file"
        accept="image/jpeg,image/png,image/webp"
        // 휴대폰에서 바로 뒤쪽 카메라를 연다. 컴퓨터에서는 파일을 고른다
        capture={camera ? "environment" : undefined}
        disabled={disabled}
        className="sr-only"
        onChange={(event) => {
          const file = event.target.files?.[0];
          // 같은 파일을 다시 골라도 올라가게 비운다
          event.target.value = "";
          if (file) onPick(file);
        }}
      />
    </label>
  );
}

/** 알아본 결과를 보여 주고 고친다. 옷이 없거나 여러 벌이면 먼저 묻는다 */
function Confirm({
  file,
  reading,
  locked,
  disabled,
  onAgain,
  onDone,
}: {
  file: File;
  reading: LensReading;
  locked: string[];
  disabled: boolean;
  onAgain: () => void;
  onDone: (slot: ClothingSlot, color: Color) => void;
}) {
  const { found, sample } = reading;
  const only = found.length === 1 ? found[0] : undefined;
  const [asking, setAsking] = useState(!only);
  const [slot, setSlot] = useState<ClothingSlot | "">(only?.slot ?? "");
  const [color, setColor] = useState<Color>(only?.color ?? null);
  const [url, setUrl] = useState<string>();
  useEffect(() => {
    const made = URL.createObjectURL(file);
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [file]);

  const again = (
    <button
      type="button"
      className={outline}
      disabled={disabled}
      onClick={onAgain}
    >
      다른 사진 고르기
    </button>
  );
  return (
    <div className="flex flex-col gap-3">
      <div className="flex gap-3">
        <img
          src={url}
          alt="고른 사진"
          className="h-32 w-24 flex-none rounded-md bg-[#e6e9ee] object-cover"
        />
        {sample && (
          <div className="flex flex-col items-start gap-2">
            <span className="rounded bg-neutral-100 px-2 py-1 text-xs font-bold">
              예시
            </span>
            <p className={note}>
              아직 사진 속 옷을 진짜로 알아보지 못해요. 아래는 예시로 채운
              값이니 종류와 색을 직접 확인하고 고쳐 주세요.
            </p>
          </div>
        )}
      </div>
      {asking ? (
        <div
          role="group"
          aria-label="어떻게 할까요"
          className="flex flex-col items-start gap-2"
        >
          <h3 className="text-[15px] font-bold break-keep">
            {found.length === 0
              ? "사진에서 옷을 찾지 못했어요. 어떻게 할까요?"
              : `옷이 ${found.length}벌 보여요. 어느 옷을 넣을까요?`}
          </h3>
          {found.map((item, i) => (
            <button
              key={i}
              type="button"
              className={outline}
              disabled={disabled}
              onClick={() => {
                setSlot(item.slot);
                setColor(item.color);
                setAsking(false);
              }}
            >
              {clothingName(item)}
            </button>
          ))}
          <button
            type="button"
            className={outline}
            disabled={disabled}
            onClick={() => setAsking(false)}
          >
            종류를 직접 고르기
          </button>
          {again}
        </div>
      ) : (
        <form
          aria-label="알아본 결과"
          className="flex flex-col gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            if (slot) onDone(slot, color);
          }}
        >
          <label className="flex flex-col gap-1 text-sm font-bold">
            종류
            <select
              required
              className={field}
              value={slot}
              onChange={(event) => setSlot(event.target.value as ClothingSlot)}
            >
              <option value="" disabled>
                골라 주세요
              </option>
              {slots.map((name) => (
                <option key={name} value={name}>
                  {slotLabels[name]}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm font-bold">
            색
            <select
              className={field}
              value={color ?? ""}
              onChange={(event) =>
                setColor((event.target.value || null) as Color)
              }
            >
              <option value="">모르겠어요</option>
              {Object.entries(colorLabels).map(([value, name]) => (
                <option key={value} value={value}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          {slot && locked.includes(slot) && (
            <p className={note}>
              {slotLabels[slot]} 칸을 고정했어요. 고정을 풀면 넣을 수 있어요
            </p>
          )}
          <button
            type="submit"
            className={solid}
            disabled={disabled || !slot || locked.includes(slot)}
          >
            {slot ? `${slotLabels[slot]} 칸에 넣기` : "칸에 넣기"}
          </button>
          {again}
        </form>
      )}
    </div>
  );
}
