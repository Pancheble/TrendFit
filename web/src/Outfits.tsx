import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { fetchMe } from "./Account";
import { api, type Outfit } from "./api/client";
import { categoryLabels } from "./labels";
import { useStartTryOn } from "./TryOn";
import { Heart, HeartButton } from "./wish";

const won = (price: number) => `${price.toLocaleString("ko-KR")}원`;
const badge =
  "rounded bg-neutral-100 px-1.5 py-1 text-[11px] leading-none font-semibold text-neutral-600";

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
function Cover({ outfit }: { outfit: Outfit }) {
  return (
    <span className="grid aspect-[4/5] grid-cols-2 gap-0.5 overflow-hidden rounded-lg bg-[#e6e9ee]">
      {outfit.items.map((item) => (
        <img
          key={item.id}
          src={item.image_url ?? undefined}
          alt=""
          loading="lazy"
          className="size-full min-h-0 object-cover"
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
                <span className="whitespace-nowrap">{won(outfit.total)}</span>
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

export function OutfitList() {
  const outfits = useOutfits();
  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 py-5 md:py-8">
      <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
        코디
      </h1>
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
  const outfits = useOutfits();
  const outfit = outfits.data?.find((o) => o.id === id);
  const others = outfits.data?.filter((o) => o.id !== id) ?? [];
  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 py-5 md:py-8">
      <Link to="/outfits" className="self-start py-2 text-[15px] font-bold">
        ‹ 목록으로
      </Link>
      {outfits.isPending && <p role="status">불러오는 중이에요</p>}
      {outfits.isError && <p role="alert">코디를 불러오지 못했어요.</p>}
      {outfits.data && !outfit && <p>없는 코디예요.</p>}
      {/* 코디가 바뀌면 고른 사이즈를 버린다 */}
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
  const client = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const [picked, setPicked] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const [asking, setAsking] = useState(false);
  const tryOn = useStartTryOn();

  const soldOut = outfit.items.filter((p) => p.stock === 0);
  const available = outfit.items.filter((p) => p.stock > 0);
  /** 사이즈가 하나뿐이면 고르지 않아도 된다. 그 사이 품절된 선택은 버린다 */
  const sizeOf = (product: Outfit["items"][number]) => {
    const only = product.sizes.length === 1 ? product.sizes[0] : undefined;
    const size = only?.size ?? picked[product.id];
    return product.sizes.find((s) => s.size === size && s.stock > 0)?.size;
  };

  const add = useMutation({
    mutationFn: async (skip: boolean) => {
      const { data, error } = await api.POST("/api/outfits/{outfit_id}/cart", {
        params: { path: { outfit_id: outfit.id } },
        body: {
          sizes: Object.fromEntries(
            available.map((p) => [p.id, sizeOf(p) ?? ""]),
          ),
          skip_sold_out: skip,
        },
      });
      if (data) return data;
      const detail = error && "detail" in error ? error.detail : undefined;
      throw new Error(
        typeof detail === "string" ? detail : "장바구니에 담지 못했어요",
      );
    },
    onSuccess: (data) => {
      setAsking(false);
      client.setQueryData(["cart", me.data?.id], data);
    },
    // 그 사이에 재고가 바뀌었을 수 있다
    onError: () => client.invalidateQueries({ queryKey: ["outfits"] }),
  });

  function submit(skip: boolean) {
    add.reset();
    tryOn.reset();
    if (me.data === null)
      return setMessage("로그인하면 담을 수 있어요. 위의 로그인을 눌러 주세요");
    const missing = available.find((p) => !sizeOf(p));
    if (missing)
      return setMessage(`${missing.name}의 사이즈를 먼저 골라 주세요`);
    setMessage("");
    if (soldOut.length > 0 && !skip) return setAsking(true);
    add.mutate(skip);
  }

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
              총액 <strong>{won(outfit.total)}</strong>
              {soldOut.length > 0 &&
                ` · 품절 빼고 ${won(outfit.available_total)}`}
            </p>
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
                  className="max-w-full truncate text-sm text-neutral-700"
                >
                  {product.name}
                </Link>
                <p className="font-bold tabular-nums">{won(product.price)}</p>
                {product.stock === 0 ? (
                  <span className={badge}>품절</span>
                ) : (
                  product.sizes.length > 1 && (
                    <select
                      aria-label={`${product.name} 사이즈`}
                      className="h-11 max-w-full rounded-lg border border-neutral-300 bg-white px-2 text-sm"
                      value={sizeOf(product) ?? ""}
                      onChange={(event) => {
                        setPicked({
                          ...picked,
                          [product.id]: event.target.value,
                        });
                        setMessage("");
                        add.reset();
                      }}
                    >
                      <option value="">사이즈 고르기</option>
                      {product.sizes.map((s) => (
                        <option
                          key={s.size}
                          value={s.size}
                          disabled={s.stock === 0}
                        >
                          {s.size}
                          {s.stock === 0 && " · 품절"}
                        </option>
                      ))}
                    </select>
                  )
                )}
              </div>
              <HeartButton
                id={product.id}
                name={product.name}
                className="size-11 flex-none"
              />
            </li>
          ))}
        </ol>

        {asking && soldOut.length > 0 && (
          <div
            role="group"
            aria-label="품절 상품 처리"
            className="flex flex-col gap-2 rounded-lg bg-neutral-100 p-4 text-sm"
          >
            <p className="font-bold">
              품절 상품이 {soldOut.length}개 있어요. 어떻게 할까요?
            </p>
            {available.length > 0 && (
              <button
                type="button"
                className="h-12 rounded-lg bg-neutral-900 font-bold text-white disabled:bg-neutral-400"
                disabled={add.isPending}
                onClick={() => submit(true)}
              >
                품절 빼고 {won(outfit.available_total)} 담기
              </button>
            )}
            {soldOut.map((product) => (
              <Link
                key={product.id}
                to={similar(product)}
                className="flex min-h-12 items-center justify-center rounded-lg border border-neutral-900 bg-white px-3 text-center font-bold"
              >
                {product.name} 대신 비슷한 상품 보기
              </Link>
            ))}
          </div>
        )}

        <button
          type="button"
          className="h-14 rounded-lg border border-neutral-900 text-base font-bold disabled:border-neutral-300 disabled:text-neutral-400"
          disabled={tryOn.isPending}
          onClick={() => {
            add.reset();
            if (me.data === null)
              return setMessage(
                "로그인하면 입어 볼 수 있어요. 위의 로그인을 눌러 주세요",
              );
            setMessage("");
            tryOn.mutate(outfit.id);
          }}
        >
          입어 보기
        </button>
        <button
          type="button"
          className="h-14 rounded-lg bg-neutral-900 text-base font-bold text-white disabled:bg-neutral-300"
          disabled={available.length === 0 || add.isPending}
          onClick={() => submit(false)}
        >
          {available.length === 0
            ? "모두 품절이에요"
            : `${won(outfit.available_total)} 한 번에 담기`}
        </button>
        <p role="status" className="min-h-5 text-sm text-[#c81e5b]">
          {message || add.error?.message || tryOn.error?.message}
          {add.isSuccess && !message && (
            <span className="text-neutral-900">
              장바구니에 담았어요.{" "}
              <Link to="/cart" className="font-bold underline">
                장바구니 보기
              </Link>
            </span>
          )}
        </p>
      </div>
    </div>
  );
}

/** ponytail: 같은 카테고리와 색에서 품절을 뺀 목록. 추천 모델이 생기면 바꾼다 */
function similar({ attributes }: Outfit["items"][number]) {
  const query = new URLSearchParams({
    category: attributes.category,
    in_stock: "true",
  });
  if (attributes.color) query.set("color", attributes.color.name);
  return `/products?${query}`;
}
