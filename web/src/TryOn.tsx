import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { fetchMe } from "./Account";
import {
  api,
  type Choice,
  type Clothing,
  type Person,
  type Product,
  type SwapIn,
  type Tryon,
  type TryonSetup,
} from "./api/client";
import { hairLabels, slotLabels } from "./labels";
import { clothingName, Lens } from "./Lens";
import {
  AddLook,
  SizeSelect,
  totalOf,
  unpriced,
  useLookCart,
  won,
} from "./LookCart";
import { BodyForm, consentOf, PersonPicker, useSetup } from "./TryOnPerson";
import { HeartButton } from "./wish";

type SlotName = SwapIn["slot"];
// 지금 칸의 상품에는 사이즈가 있고 바꾼 뒤에는 없다. 둘에 다 있는 것만 본다
type Wearing = Pick<
  NonNullable<Tryon["candidate"]>,
  "slot" | "product" | "hair" | "mine"
>;

const swappable: SlotName[] = ["bottom", "hair", "lip"];
const chip =
  "h-11 flex-none rounded-full border border-neutral-300 px-4 text-sm aria-pressed:border-neutral-900 aria-pressed:bg-neutral-900 aria-pressed:font-bold aria-pressed:text-white disabled:text-neutral-400";
const outline =
  "h-13 rounded-lg border border-neutral-300 px-4 font-bold disabled:text-neutral-400";

/** 다른 화면에 가 있는 동안에도 알려 주려고, 마지막에 연 입어 보기를 기억한다 */
const LAST = "last-tryon";

/** 서버가 알려 준 이유가 있으면 그대로 보여 준다 */
export function reason(error: unknown, fallback: string) {
  const detail =
    error && typeof error === "object" && "detail" in error
      ? error.detail
      : undefined;
  return new Error(typeof detail === "string" ? detail : fallback);
}

const working = (tryon: Tryon | undefined) =>
  !!tryon &&
  (tryon.image_pending ||
    tryon.candidate?.status === "queued" ||
    tryon.candidate?.status === "running");

function useTryon(id: string | null) {
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const userId = me.data?.id;
  const queryKey = ["tryon", userId, id];
  const tryon = useQuery({
    queryKey,
    enabled: userId !== undefined && !!id,
    retry: false,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/tryons/{tryon_id}", {
        params: { path: { tryon_id: id ?? "" } },
      });
      if (!data) throw reason(error, "입어 보기를 불러오지 못했어요");
      return data;
    },
    // 만드는 동안만 물어본다
    refetchInterval: (query) => (working(query.state.data) ? 1000 : false),
  });
  return { me, tryon, queryKey };
}

export function useStartTryOn() {
  const navigate = useNavigate();
  return useMutation({
    mutationFn: async (outfitId: string) => {
      const { data, error } = await api.POST("/api/tryons", {
        body: { outfit_id: outfitId },
      });
      if (!data) throw reason(error, "입어 보기를 열지 못했어요");
      return data;
    },
    onSuccess: (tryon) => {
      sessionStorage.setItem(LAST, tryon.id);
      navigate(`/tryon/${tryon.id}`);
    },
  });
}

/** 입어 보기 말고 다른 화면에 있을 때, 바꾼 이미지가 어떻게 됐는지 알려 준다 */
export function TryOnStatus() {
  const { pathname } = useLocation();
  const id = sessionStorage.getItem(LAST);
  const away = !pathname.startsWith("/tryon/");
  const { tryon } = useTryon(away ? id : null);
  const status = tryon.data?.candidate?.status;
  if (!away || tryon.isError || !status) return null;
  return (
    <Link
      to={`/tryon/${id}`}
      className="fixed bottom-20 left-1/2 z-10 -translate-x-1/2 rounded-full bg-neutral-900 px-5 py-3 text-sm font-bold whitespace-nowrap text-white shadow-lg"
    >
      <span role="status">
        {status === "done"
          ? "입어 본 이미지가 다 됐어요"
          : status === "failed"
            ? "이미지를 만들지 못했어요"
            : "입어 볼 이미지를 만드는 중이에요"}
      </span>{" "}
      ›
    </Link>
  );
}

export function TryOn() {
  const { id = "" } = useParams();
  const { me, tryon, queryKey } = useTryon(id);
  const setup = useSetup(me.data?.id);
  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-5 px-4 py-5 md:py-8">
      <Link
        to={
          tryon.data?.outfit_id
            ? `/outfits/${tryon.data.outfit_id}`
            : "/outfits"
        }
        className="self-start py-2 text-[15px] font-bold"
      >
        ‹ 코디로
      </Link>
      <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
        입어 보기
      </h1>
      {me.data === null && (
        <p>로그인하면 입어 볼 수 있어요. 위의 로그인을 눌러 주세요.</p>
      )}
      {tryon.isLoading && <p role="status">불러오는 중이에요</p>}
      {setup.isError && <p role="alert">{setup.error.message}</p>}
      {tryon.data && setup.data ? (
        // 치수와 동의를 받고, 모습을 골라야 입어 볼 수 있다
        !setup.data.body || !consentOf(setup.data, "body").agreed ? (
          <BodyForm setup={setup.data} />
        ) : (
          <>
            <PersonPicker setup={setup.data} queryKey={queryKey} id={id} />
            {setup.data.person && (
              <Room
                key={id}
                tryon={tryon.data}
                queryKey={queryKey}
                setup={setup.data}
                person={setup.data.person}
              />
            )}
          </>
        )
      ) : (
        tryon.isError && <p role="alert">{tryon.error.message}</p>
      )}
    </main>
  );
}

type Change =
  | { kind: "swap"; slot: SlotName; value: string; elapsed?: number }
  | { kind: "wear"; clothingId: string }
  | { kind: "redraw" }
  | { kind: "lock"; slots: Tryon["slots"][number]["slot"][] }
  | { kind: "decide"; jobId: string; choice: Choice };

const thanks: Record<Choice, string> = {
  keep: "남겼어요. 이어서 다른 칸도 바꿔 보세요",
  only_this_time: "이번만 쓰고 취향으로 기억하지 않을게요",
  awkward: "전 모습으로 되돌렸어요. 취향에는 넣지 않아요",
};

/** 이보다 오래 걸리면 화면을 켜 둔 채 자리를 비운 것으로 보고 남기지 않는다 */
const AWAY_MS = 5 * 60 * 1000;

/** key가 바뀐 뒤 화면이 보인 시간(ms)을 읽는 함수를 돌려준다. 가려진 동안은 빼고 잰다 */
function useLookTime(key: string) {
  const seen = useRef({ sum: 0, since: null as number | null });
  useEffect(() => {
    const now = () => (document.hidden ? null : performance.now());
    seen.current = { sum: 0, since: now() };
    const onChange = () => {
      const { sum, since } = seen.current;
      seen.current = {
        sum: sum + (since === null ? 0 : performance.now() - since),
        since: now(),
      };
    };
    document.addEventListener("visibilitychange", onChange);
    return () => document.removeEventListener("visibilitychange", onChange);
  }, [key]);
  return () => {
    const { sum, since } = seen.current;
    const ms = Math.round(
      sum + (since === null ? 0 : performance.now() - since),
    );
    return ms <= AWAY_MS ? ms : undefined;
  };
}

function Room({
  tryon,
  queryKey,
  setup,
  person,
}: {
  tryon: Tryon;
  queryKey: unknown[];
  setup: TryonSetup;
  person: Person;
}) {
  const client = useQueryClient();
  const [slot, setSlot] = useState<SlotName>("bottom");
  const { candidate } = tryon;
  // 담는 것은 지금 모습이다. 고르기 전인 바꾼 뒤는 넣지 않는다
  const cart = useLookCart({
    items: tryon.slots.flatMap((s) => (s.product ? [s.product] : [])),
    storageKey: tryon.id,
    send: (body) =>
      api.POST("/api/tryons/{tryon_id}/cart", {
        params: { path: { tryon_id: tryon.id } },
        body,
      }),
    refresh: "tryon",
  });

  const change = useMutation({
    mutationFn: async (to: Change) => {
      const path = { tryon_id: tryon.id };
      const { data, error } =
        to.kind === "swap"
          ? await api.POST("/api/tryons/{tryon_id}/swaps", {
              params: { path },
              body: {
                job_id: crypto.randomUUID(),
                slot: to.slot,
                value: to.value,
                elapsed_ms: to.elapsed,
              },
            })
          : to.kind === "wear"
            ? await api.POST("/api/tryons/{tryon_id}/clothes", {
                params: { path },
                body: {
                  job_id: crypto.randomUUID(),
                  clothing_id: to.clothingId,
                },
              })
            : to.kind === "redraw"
              ? await api.PUT("/api/tryons/{tryon_id}/person", {
                  params: { path },
                  body: { person },
                })
              : to.kind === "lock"
                ? await api.PUT("/api/tryons/{tryon_id}/locks", {
                    params: { path },
                    body: { slots: to.slots },
                  })
                : await api.POST(
                    "/api/tryons/{tryon_id}/swaps/{job_id}/decision",
                    {
                      params: { path: { ...path, job_id: to.jobId } },
                      body: { choice: to.choice },
                    },
                  );
      if (!data) throw reason(error, "바꾸지 못했어요. 다시 해 주세요");
      return data;
    },
    onSuccess: async (data) => {
      // 먼저 보낸 조회가 늦게 와서 새 상태를 덮지 않게 한다
      await client.cancelQueries({ queryKey });
      client.setQueryData(queryKey, data);
      cart.say("");
    },
    onError: () => client.invalidateQueries({ queryKey }),
  });

  // 바꾼 뒤가 나오거나 없어지면 그 칸을 새로 보기 시작한 것이다
  const lookedFor = useLookTime(`${slot}:${candidate?.job_id ?? ""}`);
  const busy = change.isPending;
  const locked = tryon.slots.filter((s) => s.locked).map((s) => s.slot);
  const now = tryon.slots.find((s) => s.slot === slot);
  const valueOf = (w: Wearing | null | undefined) => w?.product?.id ?? w?.hair;
  const mine = tryon.slots.flatMap((s) => (s.mine ? [s.mine.id] : []));
  const wear = (it: Clothing) =>
    change.mutate({ kind: "wear", clothingId: it.id });
  const done = change.isSuccess && change.variables.kind === "decide";

  return (
    <div className="grid items-start gap-6 md:grid-cols-[7fr_5fr] md:gap-8">
      <div className="flex min-w-0 flex-col gap-4">
        <div className="grid grid-cols-2 gap-2 md:gap-4">
          <Panel title="지금" image={tryon.image} alt="지금 모습">
            {tryon.image_pending ? (
              <p role="status">이미지를 만드는 중이에요</p>
            ) : (
              <p>이미지를 만들지 못했어요. 칸은 그대로 바꿀 수 있어요</p>
            )}
          </Panel>
          <Panel
            title={
              candidate ? `바꾼 뒤 · ${slotLabels[candidate.slot]}` : "바꾼 뒤"
            }
            image={candidate?.image ?? null}
            alt={`${candidate ? slotLabels[candidate.slot] : ""} 바꾼 모습`}
          >
            {!candidate && <p>칸을 골라 하나씩 바꿔 보세요</p>}
            {candidate?.status === "failed" && (
              <p role="alert">만들지 못했어요. 지금 모습은 그대로예요</p>
            )}
            {candidate && candidate.status !== "failed" && (
              <p role="status">만드는 중이에요. 다른 상품을 보고 와도 돼요</p>
            )}
          </Panel>
        </div>
        {(tryon.image?.sample || candidate?.image?.sample) && (
          <p className="text-[13px] text-neutral-600">
            아직 진짜 편집이 아닌 예시 그림이에요. 실제 핏과 색은 달라요.
          </p>
        )}

        {candidate?.status === "failed" && (
          <button
            type="button"
            className={outline}
            disabled={busy}
            onClick={() =>
              candidate.mine
                ? wear(candidate.mine)
                : change.mutate({
                    kind: "swap",
                    slot: candidate.slot as SlotName,
                    value: valueOf(candidate) ?? "",
                  })
            }
          >
            다시 만들기
          </button>
        )}
        {candidate?.status === "done" && (
          <div
            role="group"
            aria-label="바꾼 뒤 고르기"
            className="flex flex-col gap-2 rounded-lg border border-neutral-200 p-4"
          >
            <h2 className="text-lg font-bold">
              {slotLabels[candidate.slot]} 어때요?
            </h2>
            <p className="text-sm text-neutral-600">
              {candidate.mine
                ? "내 옷은 취향으로 기억하지 않고, 결제할 때 빠져요"
                : `남기면 ${slotLabels[candidate.slot]} 취향으로만 기억해요`}
            </p>
            {(
              [
                ["keep", "이걸로 이어서 바꾸기"],
                ["only_this_time", "이번만"],
                ["awkward", "편집이 어색해요"],
              ] as const
            )
              // 내 옷은 취향으로 배우지 않아서 "이번만"이 따로 없다
              .filter(([c]) => !candidate.mine || c !== "only_this_time")
              .map(([choice, name]) => (
                <button
                  key={choice}
                  type="button"
                  className={
                    choice === "keep"
                      ? "h-13 rounded-lg bg-neutral-900 px-4 font-bold text-white disabled:bg-neutral-400"
                      : outline
                  }
                  disabled={busy}
                  onClick={() =>
                    change.mutate({
                      kind: "decide",
                      jobId: candidate.job_id,
                      choice,
                    })
                  }
                >
                  {name}
                </button>
              ))}
          </div>
        )}
        {change.isError && (
          <p role="alert" className="text-sm text-[#c81e5b]">
            {change.error.message}
          </p>
        )}
        {done && change.variables.kind === "decide" && (
          <p role="status" className="text-sm font-semibold">
            {thanks[change.variables.choice]}
          </p>
        )}
      </div>

      <section
        aria-label="바꿀 칸"
        className="flex min-w-0 flex-col gap-3 md:row-span-2"
      >
        <Lens
          setup={setup}
          worn={mine}
          locked={locked}
          disabled={busy}
          onWear={wear}
          onRemoved={(id) =>
            // 입고 있던 옷을 지우면 그 이미지도 지워져서 빈 칸으로 다시 그린다
            mine.includes(id)
              ? change.mutate({ kind: "redraw" })
              : void client.invalidateQueries({ queryKey: ["tryon"] })
          }
        />
        <div className="flex border-b border-neutral-200">
          {swappable.map((name) => (
            <button
              key={name}
              type="button"
              aria-pressed={slot === name}
              className="h-13 flex-1 border-b-2 border-transparent text-neutral-600 aria-pressed:border-neutral-900 aria-pressed:font-bold aria-pressed:text-neutral-900"
              onClick={() => setSlot(name)}
            >
              {slotLabels[name]}
            </button>
          ))}
        </div>
        <p className="text-sm text-neutral-600">
          {locked.includes(slot)
            ? `${slotLabels[slot]} 칸을 고정했어요. 고정을 풀면 바꿀 수 있어요`
            : "한 번에 하나만 바꿔요. 나머지는 그대로예요"}
        </p>
        <div className={locked.includes(slot) ? "opacity-40" : ""}>
          <Options
            slot={slot}
            current={valueOf(now)}
            picked={candidate?.slot === slot ? valueOf(candidate) : undefined}
            disabled={busy || locked.includes(slot)}
            onPick={(value) =>
              change.mutate({
                kind: "swap",
                slot,
                value,
                elapsed: lookedFor(),
              })
            }
          />
        </div>
      </section>

      <section className="flex min-w-0 flex-col">
        <h2 className="pb-2 text-base font-bold">지금 칸에 든 것</h2>
        <ul>
          {tryon.slots.map((worn) => (
            <Row
              key={worn.slot}
              worn={worn}
              size={
                worn.product && (
                  <SizeSelect cart={cart} product={worn.product} />
                )
              }
              disabled={busy}
              onLock={() =>
                change.mutate({
                  kind: "lock",
                  slots: worn.locked
                    ? locked.filter((s) => s !== worn.slot)
                    : [...locked, worn.slot],
                })
              }
            />
          ))}
        </ul>
        <div className="flex flex-col gap-3 pt-3">
          <p className="text-[15px] text-neutral-600 tabular-nums">
            총액 <strong>{totalOf(cart.items, tryon.total)}</strong>
            {unpriced(cart.items)}
            {mine.length > 0 && ` · 내 옷 ${mine.length}벌 빼고`}
            {cart.soldOut.some((p) => p.stock === 0 && p.price !== null) &&
              ` · 품절 빼고 ${won(tryon.available_total)}`}
          </p>
          {candidate && (
            <p className="text-sm text-neutral-600">
              바꾼 뒤는 고르기 전에는 담기지 않아요
            </p>
          )}
          <AddLook
            cart={cart}
            label="이 코디 담기"
            availableTotal={tryon.available_total}
            disabled={busy}
          />
        </div>
      </section>
    </div>
  );
}

function Panel({
  title,
  image,
  alt,
  children,
}: {
  title: string;
  image: Tryon["image"];
  alt: string;
  children: ReactNode;
}) {
  return (
    <figure className="flex min-w-0 flex-col gap-2">
      <figcaption className="text-[15px] font-bold">{title}</figcaption>
      <div className="relative grid aspect-[3/4] place-items-center overflow-hidden rounded-lg bg-[#e6e9ee]">
        {image ? (
          <>
            <img
              key={image.url}
              src={image.url}
              alt={image.sample ? `${alt} (예시)` : alt}
              className="size-full object-cover"
            />
            {image.sample && (
              <span className="absolute top-2 left-2 rounded bg-white px-2 py-1 text-xs font-bold">
                예시
              </span>
            )}
          </>
        ) : (
          <div className="px-4 text-center text-sm break-keep text-neutral-600">
            {children}
          </div>
        )}
      </div>
    </figure>
  );
}

function Row({
  worn,
  size,
  disabled,
  onLock,
}: {
  worn: Tryon["slots"][number];
  size: ReactNode;
  disabled: boolean;
  onLock: () => void;
}) {
  const { product, hair, mine } = worn;
  const name = slotLabels[worn.slot];
  return (
    <li className="flex items-center gap-3 border-t border-neutral-200 py-2.5">
      {(product || mine) && (
        <img
          src={mine?.photo_url ?? product?.image_url ?? undefined}
          alt=""
          className="h-18 w-15 flex-none rounded-md bg-[#e6e9ee] object-cover"
        />
      )}
      <div className="flex min-w-0 flex-1 flex-col items-start">
        <p className="text-[13px] font-bold">{name}</p>
        {product ? (
          <Link
            to={`/products/${product.id}`}
            state={{ from: "tryon" }}
            className="max-w-full truncate text-sm text-neutral-700"
          >
            {product.name}
          </Link>
        ) : (
          <p className="text-sm text-neutral-600">
            {hair
              ? hairLabels[hair]
              : mine
                ? `내 옷 · ${clothingName(mine)}`
                : "아직 안 골랐어요"}
          </p>
        )}
        {product && (
          <p className="text-sm font-bold tabular-nums">{won(product.price)}</p>
        )}
        {size}
      </div>
      {product && (
        <HeartButton
          id={product.id}
          name={product.name}
          className="size-11 flex-none"
        />
      )}
      <button
        type="button"
        aria-label={`${name} 고정`}
        aria-pressed={worn.locked}
        className={chip}
        disabled={disabled}
        onClick={onLock}
      >
        {worn.locked ? "고정됨" : "고정"}
      </button>
    </li>
  );
}

function Options({
  slot,
  current,
  picked,
  disabled,
  onPick,
}: {
  slot: SlotName;
  current: string | null | undefined;
  picked: string | null | undefined;
  disabled: boolean;
  onPick: (value: string) => void;
}) {
  // ponytail: 인기순 첫 쪽(48개)만 보여 준다. 취향 모델(#52)이 생기면 그 순서로 바꾼다
  const products = useQuery({
    queryKey: ["tryon-options", slot],
    enabled: slot !== "hair",
    queryFn: async (): Promise<Product[]> => {
      if (slot === "hair") return [];
      const { data } = await api.GET("/api/products", {
        params: { query: { category: slot, in_stock: true } },
      });
      if (!data) throw new Error("고를 상품을 불러오지 못했어요");
      // 사진이 없으면 입혀 볼 수 없다
      return data.items.filter((p) => p.image_url);
    },
  });

  if (slot === "hair")
    return (
      <div className="flex flex-wrap gap-2">
        {Object.entries(hairLabels).map(([value, name]) => (
          <button
            key={value}
            type="button"
            aria-pressed={picked === value}
            className={chip}
            disabled={disabled || current === value || picked === value}
            onClick={() => onPick(value)}
          >
            {name}
            {current === value && " · 지금"}
          </button>
        ))}
      </div>
    );
  if (products.isError) return <p role="alert">{products.error.message}</p>;
  if (!products.data) return <p role="status">불러오는 중이에요</p>;
  return (
    <ul className="-mr-4 flex gap-2.5 overflow-x-auto pr-4 pb-2 md:mr-0 md:grid md:max-h-[640px] md:grid-cols-3 md:overflow-y-auto md:pr-1">
      {products.data.map((product) => (
        <li key={product.id} className="w-28 flex-none md:w-auto">
          <button
            type="button"
            aria-pressed={picked === product.id}
            className="group flex w-full flex-col gap-1 text-left disabled:text-neutral-500"
            disabled={
              disabled || current === product.id || picked === product.id
            }
            onClick={() => onPick(product.id)}
          >
            <img
              src={product.image_url ?? undefined}
              alt=""
              loading="lazy"
              className="aspect-[4/5] w-full rounded-lg border-2 border-transparent bg-[#e6e9ee] object-cover group-aria-pressed:border-neutral-900"
            />
            <span className="line-clamp-2 text-[13px] break-keep">
              {product.name}
            </span>
            <span className="text-[13px] font-bold tabular-nums">
              {current === product.id ? "지금 입은 것" : won(product.price)}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}
