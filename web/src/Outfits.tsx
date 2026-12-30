import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router";
import { fetchMe } from "./Account";
import { api, type Outfit } from "./api/client";
import { categoryLabels } from "./labels";
import {
  AddLook,
  buyable,
  SizeSelect,
  totalOf,
  SeenPrices,
  unpriced,
  useLookCart,
  won,
} from "./LookCart";
import { useStartTryOn } from "./TryOn";
import { Heart, HeartButton } from "./wish";

/** 저장한 코디. 찜과 같은 방식이다 */
function useSavedOutfits() {
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const userId = me.data?.id;
  const list = useQuery({
    queryKey: ["saved-outfits", userId],
    enabled: userId !== undefined,
    queryFn: async () => {
      const { data } = await api.GET("/api/me/outfits");
      if (!data) throw new Error("저장한 코디를 불러오지 못했어요");
      return data;
    },
  });
  return { me, list };
}

function SaveButton({ outfit }: { outfit: Outfit }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const { me, list } = useSavedOutfits();
  const on = !!list.data?.some((o) => o.id === outfit.id);
  const toggle = useMutation({
    mutationFn: async () => {
      const params = { path: { outfit_id: outfit.id } };
      const { response } = on
        ? await api.DELETE("/api/me/outfits/{outfit_id}", { params })
        : await api.PUT("/api/me/outfits/{outfit_id}", { params });
      if (!response.ok) throw new Error();
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ["saved-outfits"] }),
  });
  return (
    <button
      type="button"
      aria-label={`${outfit.name} ${on ? "저장 취소" : "저장"}`}
      aria-pressed={on}
      className="grid size-11 flex-none place-items-center"
      disabled={toggle.isPending}
      onClick={() => {
        // 로그인하지 않았으면 로그인이 필요하다고 알려 주는 찜 화면으로 보낸다
        if (me.data === null) navigate("/wishlist");
        else if (list.data) toggle.mutate();
      }}
    >
      <Heart fill={on ? "#c81e5b" : "none"} stroke="#8b9099" />
      {toggle.isError && (
        <span role="alert" className="sr-only">
          코디를 저장하지 못했어요
        </span>
      )}
    </button>
  );
}

/** 코디 사진은 따로 없어 상품 그림을 모아 보여 준다 */
export function Cover({
  outfit,
  className = "aspect-[4/5]",
}: {
  outfit: Pick<Outfit, "items">;
  className?: string;
}) {
  return (
    <span
      className={`${className} grid auto-rows-fr grid-cols-2 gap-0.5 overflow-hidden rounded-lg bg-[#e6e9ee]`}
    >
      {outfit.items.map((item, i) => (
        <img
          key={item.id}
          src={item.image_url ?? undefined}
          alt=""
          loading="lazy"
          // 홀수면 첫 상품을 넓게 두어 빈칸을 없앤다
          className={`size-full min-h-0 object-cover ${i === 0 && outfit.items.length % 2 ? "col-span-2" : ""}`}
        />
      ))}
    </span>
  );
}

function Cards({ outfits }: { outfits: Outfit[] }) {
  return (
    <ul className="grid grid-cols-2 gap-x-3 gap-y-5 md:grid-cols-4">
      {outfits.map((outfit) => (
        <li key={outfit.id} className="min-w-0">
          <Link to={`/outfits/${outfit.id}`} className="block hover:opacity-80">
            <Cover outfit={outfit} />
          </Link>
          <div className="flex items-start justify-between gap-1">
            <Link to={`/outfits/${outfit.id}`} className="min-w-0 pt-2">
              <p className="text-sm font-semibold break-keep">{outfit.name}</p>
              <p className="text-[13px] text-neutral-600 tabular-nums">
                상품 {outfit.items.length}개 ·{" "}
                <span className="whitespace-nowrap">
                  {totalOf(outfit.items, outfit.total)}
                </span>
              </p>
            </Link>
            <SaveButton outfit={outfit} />
          </div>
        </li>
      ))}
    </ul>
  );
}

function useOutfits() {
  return useQuery({
    queryKey: ["outfits"],
    // 가격과 재고가 바뀌었을 수 있으니 열 때마다 다시 받는다
    staleTime: 0,
    queryFn: async () => {
      const { data } = await api.GET("/api/outfits");
      if (!data) throw new Error("코디를 불러오지 못했어요");
      return data;
    },
  });
}

/** 코디 하나. 말로 고쳐 저장한 코디는 목록에 없어 따로 받는다 */
export function useOutfit(id: string) {
  const outfits = useOutfits();
  const shared = outfits.data?.find((o) => o.id === id);
  const mine = useQuery({
    queryKey: ["outfits", id],
    enabled: outfits.isSuccess && !shared,
    queryFn: async () => {
      const { data, response } = await api.GET("/api/outfits/{outfit_id}", {
        params: { path: { outfit_id: id } },
      });
      if (!data && response.status !== 404)
        throw new Error("코디를 불러오지 못했어요");
      return data ?? null;
    },
  });
  return {
    outfits,
    outfit: shared ?? mine.data,
    isPending:
      outfits.isPending || (outfits.isSuccess && !shared && mine.isPending),
    isError: outfits.isError || mine.isError,
  };
}

export function OutfitList() {
  const outfits = useOutfits();
  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 py-5 md:py-8">
      <div className="flex items-baseline justify-between gap-3">
        <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
          코디
        </h1>
        <Link to="/outfits/make" className="py-2 text-sm underline">
          코디 만들기
        </Link>
      </div>
      {outfits.isPending && <p role="status">불러오는 중이에요</p>}
      {outfits.isError && <p role="alert">코디를 불러오지 못했어요.</p>}
      {outfits.data && <Cards outfits={outfits.data} />}
    </main>
  );
}

/** 찜 화면에 함께 보인다 */
export function SavedOutfits() {
  const { list } = useSavedOutfits();
  if (list.isError) return <p role="alert">저장한 코디를 불러오지 못했어요.</p>;
  if (!list.data?.length) return null;
  return (
    <section className="flex flex-col gap-4">
      <h2 className="text-xl font-bold md:text-2xl">저장한 코디</h2>
      <Cards outfits={list.data} />
    </section>
  );
}

export function OutfitDetail() {
  const { id = "" } = useParams();
  const { outfits, outfit, isPending, isError } = useOutfit(id);
  const others = outfits.data?.filter((o) => o.id !== id) ?? [];
  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 py-5 md:py-8">
      <Link to="/outfits" className="self-start py-2 text-[15px] font-bold">
        ‹ 목록으로
      </Link>
      {isPending && <p role="status">불러오는 중이에요</p>}
      {isError && <p role="alert">코디를 불러오지 못했어요.</p>}
      {!isPending && !isError && !outfit && <p>없는 코디예요.</p>}
      {/* 코디가 바뀌면 담기 결과를 버린다 */}
      {outfit && <Look key={outfit.id} outfit={outfit} />}
      {outfit && (
        <section className="flex flex-col gap-4">
          <h2 className="text-xl font-bold">다른 코디</h2>
          <ul className="flex gap-2 overflow-x-auto p-0.5 [scrollbar-width:none]">
            {others.map((other) => (
              <li key={other.id} className="w-18 flex-none">
                <Link
                  to={`/outfits/${other.id}`}
                  aria-label={`${other.name} 보기`}
                  className="block hover:opacity-80"
                >
                  <Cover outfit={other} />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}

function Look({ outfit }: { outfit: Outfit }) {
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const tryOn = useStartTryOn();
  const cart = useLookCart({
    items: outfit.items,
    storageKey: outfit.id,
    send: (body) =>
      api.POST("/api/outfits/{outfit_id}/cart", {
        params: { path: { outfit_id: outfit.id } },
        body,
      }),
    refresh: "outfits",
    onStart: () => tryOn.reset(),
  });
  const { soldOut } = cart;

  return (
    <div className="grid items-start gap-5 md:grid-cols-[5fr_7fr] md:gap-10">
      <Cover outfit={outfit} />
      <div className="flex min-w-0 flex-col gap-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-extrabold md:text-[26px]">
              {outfit.name}
            </h1>
            <p className="text-[15px] text-neutral-600 tabular-nums">
              총액 <strong>{totalOf(outfit.items, outfit.total)}</strong>
              {unpriced(outfit.items)}
              {soldOut.some((p) => p.stock === 0 && p.price !== null) &&
                ` · ${buyable(outfit.items, outfit.available_total)}`}
            </p>
            <SeenPrices items={outfit.items} />
          </div>
          <SaveButton outfit={outfit} />
        </div>
        <ol className="flex flex-col gap-4">
          {outfit.items.map((product, i) => (
            <li
              key={product.id}
              aria-label={product.name}
              className="flex items-center gap-3"
            >
              <span className="w-5 flex-none text-center text-xl font-extrabold text-[#c81e5b]">
                {i + 1}
              </span>
              <img
                src={product.image_url ?? undefined}
                alt=""
                className="size-20 flex-none rounded-md bg-[#e6e9ee] object-cover"
              />
              <div className="flex min-w-0 flex-1 flex-col items-start gap-1">
                <p className="text-[13px] font-bold">
                  {categoryLabels[product.attributes.category]}
                  {product.brand && ` · ${product.brand}`}
                </p>
                <Link
                  to={`/products/${product.id}`}
                  state={{ from: "outfit" }}
                  className="max-w-full truncate text-sm text-neutral-700"
                >
                  {product.name}
                </Link>
                <p className="font-bold tabular-nums">{won(product.price)}</p>
                <SizeSelect cart={cart} product={product} />
              </div>
              <HeartButton
                id={product.id}
                name={product.name}
                className="size-11 flex-none"
              />
            </li>
          ))}
        </ol>
        <Link
          to={`/outfits/${outfit.id}/talk`}
          className="flex min-h-11 items-center self-start text-sm underline"
        >
          말로 고치기
        </Link>

        <AddLook
          cart={cart}
          label={`${won(outfit.available_total)} 한 번에 담기`}
          availableTotal={outfit.available_total}
          error={tryOn.error?.message}
        >
          <button
            type="button"
            className="h-14 rounded-lg border border-neutral-900 text-base font-bold disabled:border-neutral-300 disabled:text-neutral-400"
            disabled={tryOn.isPending}
            onClick={() => {
              if (me.data === null)
                return cart.say(
                  "로그인하면 입어 볼 수 있어요. 위의 로그인을 눌러 주세요",
                );
              cart.say("");
              tryOn.mutate(outfit.id);
            }}
          >
            입어 보기
          </button>
        </AddLook>
      </div>
    </div>
  );
}
