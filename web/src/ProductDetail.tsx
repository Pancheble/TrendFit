import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { fetchMe } from "./Account";
import {
  api,
  type Clicked,
  type ProductDetail as Detail,
  type TryonSetup,
} from "./api/client";
import { MadeWith } from "./Compose";
import {
  bodyParts,
  compare,
  signed,
  type Measurements,
  type MyMeasurements,
} from "./fit";
import {
  colorLabels,
  fitLabels,
  genderLabels,
  kindLabels,
  lengthLabels,
  materialLabels,
  moodLabels,
  pageLabels,
  patternLabels,
  shelfOf,
} from "./labels";
import { outside, won } from "./LookCart";
import { agree, Consent, consentOf, useSetup } from "./TryOnPerson";
import { rememberSeen } from "./seen";
import { HeartButton } from "./wish";

// 실측을 재는 분류. 화장품과 가방에는 핏 비교를 보이지 않는다
const worn = ["outer", "top", "bottom", "dress", "shoes"];

export const columns: [keyof Measurements, string][] = [
  ["length", "총장"],
  ["shoulder", "어깨"],
  ["chest", "가슴단면"],
  ["sleeve", "소매"],
  ["waist", "허리단면"],
  ["hip", "엉덩이단면"],
  ["thigh", "허벅지단면"],
  ["rise", "밑위"],
];

const boxStyle =
  "h-13 w-full rounded-lg border border-neutral-300 bg-white px-3.5 font-normal";
const buttonStyle =
  "h-14 rounded-lg border border-neutral-900 text-base font-bold disabled:border-neutral-300 disabled:bg-neutral-100 disabled:text-neutral-500";

export function ProductDetail() {
  const { id = "" } = useParams();
  // 목록에서 눌러 왔을 때만 있다. 주소를 바로 열면 없다
  const clicked = useLocation().state as Clicked | null;
  const product = useQuery({
    queryKey: ["product", id],
    queryFn: async () => {
      const { data, response } = await api.GET("/api/products/{product_id}", {
        params: { path: { product_id: id }, query: clicked ?? {} },
      });
      if (data) {
        rememberSeen(data);
        return data;
      }
      // 주소의 ID가 틀려도(422) 없는 상품이다
      if (response.status === 404 || response.status === 422) return null;
      throw new Error("상품을 불러오지 못했어요");
    },
  });

  return (
    <main className="mx-auto max-w-[1080px] px-4 py-5 text-neutral-900 md:py-8">
      {product.isPending && <p role="status">불러오는 중이에요</p>}
      {product.isError && (
        <div role="alert">
          <p>상품을 불러오지 못했어요.</p>
          <button
            type="button"
            className="mt-2 rounded border border-neutral-400 px-3 py-1.5"
            onClick={() => product.refetch()}
          >
            다시 불러오기
          </button>
        </div>
      )}
      {product.data === null && <p>없는 상품이에요.</p>}
      {/* 상품이 바뀌면 고른 사이즈를 버린다 */}
      {product.data && <Goods key={product.data.id} product={product.data} />}
    </main>
  );
}

/** 내 치수(cm)를 읽고 저장한다. 스타일 프로필도 함께 쓴다 */
export function useMeasurements(userId: string | undefined) {
  const client = useQueryClient();
  const saved = useQuery({
    queryKey: ["measurements", userId],
    enabled: userId !== undefined,
    queryFn: async () => {
      const { data } = await api.GET("/api/me/measurements");
      if (!data) throw new Error("내 치수를 불러오지 못했어요");
      return data;
    },
  });
  // 치수를 저장하기 전에 받을 동의
  const setup = useSetup(userId);
  const save = useMutation({
    mutationFn: async (values: MyMeasurements | null) => {
      if (values) await agree(setup.data!, "body");
      const { response } = values
        ? await api.PUT("/api/me/measurements", { body: values })
        : await api.DELETE("/api/me/measurements", {
            // 입어 보기에서 넣은 키, 몸무게, 신발 사이즈는 남긴다
            params: { query: { keep_body: true } },
          });
      if (!response.ok) throw new Error("내 치수를 저장하지 못했어요");
      return values ?? {};
    },
    onSuccess: (values) =>
      client.setQueryData(["measurements", userId], values),
    // 동의했는지와 입어 보기에 쓸 치수가 달라진다
    onSettled: () =>
      client.invalidateQueries({ queryKey: ["tryon-setup", userId] }),
  });
  return { saved, setup, save };
}

function Goods({ product }: { product: Detail }) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const userId = me.data?.id;
  const { saved, setup, save } = useMeasurements(userId);
  // 로그인하지 않고 넣은 값. 이 화면에만 두고 어디에도 보내지 않는다
  const [unsaved, setUnsaved] = useState<MyMeasurements | null>(null);
  const body = userId ? saved.data : unsaved;

  const only = product.sizes.length === 1 ? product.sizes[0] : undefined;
  const [picked, setPicked] = useState(only && only.stock > 0 ? only.size : "");
  const size = product.sizes.find((s) => s.size === picked && s.stock > 0);
  const [wanted, setWanted] = useState(1);
  const quantity = Math.min(wanted, size?.stock ?? 1);
  const soldOut = product.sizes.every((s) => s.stock === 0);
  const unsold = product.price === null; // 가격 정보가 없어 살 수 없다
  // 판매처에서만 살 수 있다. 재고를 모르니 품절이라고 하지 않는다
  const shop = outside(product) ? product.source : null;
  const [message, setMessage] = useState("");
  const [tab, setTab] = useState<"info" | "size">("info");

  const { attributes, price, list_price } = product;
  const wearable = worn.includes(attributes.category);
  const color = attributes.color && colorLabels[attributes.color.name];
  const diffs = compare(size?.measurements, body);

  const addToCart = useMutation({
    mutationFn: async (body: { size: string; quantity: number }) => {
      const { data, error } = await api.POST("/api/me/cart", {
        body: { product_id: product.id, ...body },
      });
      if (data) return data;
      const detail = error?.detail;
      throw new Error(
        typeof detail === "string" ? detail : "장바구니에 담지 못했어요",
      );
    },
    onSuccess: (data) => client.setQueryData(["cart", userId], data),
    onError: () =>
      client.invalidateQueries({ queryKey: ["product", product.id] }),
  });

  function add(then?: () => void) {
    addToCart.reset();
    if (!size) return setMessage("사이즈를 먼저 골라 주세요");
    if (me.data === null)
      return setMessage("로그인하면 담을 수 있어요. 위의 로그인을 눌러 주세요");
    setMessage("");
    addToCart.mutate({ size: size.size, quantity }, { onSuccess: then });
  }

  return (
    <div className="flex flex-col gap-8">
      <div className="grid items-start gap-6 md:grid-cols-[7fr_6fr] md:gap-12">
        {product.image_url ? (
          <img
            src={product.image_url}
            alt={product.name}
            className="-mx-4 aspect-[4/5] w-[calc(100%+2rem)] max-w-none object-cover md:mx-0 md:w-full md:rounded-[20px]"
          />
        ) : (
          <div className="aspect-[4/5] rounded-[20px] bg-neutral-200" />
        )}
        <div className="flex min-w-0 flex-col gap-5">
          <div>
            <p className="text-xs text-neutral-600">
              {kindLabels[product.kind]}
            </p>
            {product.brand && <p className="font-bold">{product.brand}</p>}
          </div>
          <h1 className="text-xl font-semibold md:text-[26px]">
            {product.name}
          </h1>
          <p className="flex items-baseline gap-2 text-[26px] font-extrabold tabular-nums">
            {list_price !== null && price !== null && list_price > price && (
              <span className="text-[#c81e5b]">
                {Math.round((1 - price / list_price) * 100)}%
              </span>
            )}
            <span>{won(price)}</span>
            {list_price !== null && price !== null && list_price > price && (
              <s className="text-[15px] font-normal text-neutral-500">
                {won(list_price)}
              </s>
            )}
          </p>
          {color && (
            <label className="flex flex-col gap-2 text-sm font-semibold">
              색
              <select className={boxStyle}>
                <option>{color}</option>
              </select>
            </label>
          )}
          {unsold && (
            <p className="rounded-lg bg-neutral-100 px-4 py-3.5 text-sm">
              공급처에 가격이 없는 상품이에요. 둘러보고 찜할 수 있지만 여기서 살
              수는 없어요. 지금 파는 상품인지도 확인하지 못했어요.
            </p>
          )}
          {shop && (
            <p className="rounded-lg bg-neutral-100 px-4 py-3.5 text-sm">
              {shop.label}에서 파는 상품이에요. {shop.fetched_on}에 본 가격이고,{" "}
              {product.stock_known
                ? "재고는 그 뒤에 바뀌었을 수 있어요."
                : "재고와 사이즈는 확인하지 못했어요."}
            </p>
          )}
          {!unsold && !shop && (
            <label className="flex flex-col gap-2 text-sm font-semibold">
              사이즈
              <select
                className={boxStyle}
                value={size?.size ?? ""}
                disabled={soldOut}
                onChange={(event) => {
                  setPicked(event.target.value);
                  setWanted(1);
                  setMessage("");
                  addToCart.reset();
                }}
              >
                <option value="">
                  {soldOut
                    ? "모든 사이즈가 품절이에요"
                    : "사이즈를 골라 주세요"}
                </option>
                {product.sizes.map((s) => (
                  <option key={s.size} value={s.size} disabled={s.stock === 0}>
                    {s.size} · {s.stock === 0 ? "품절" : `재고 ${s.stock}개`}
                  </option>
                ))}
              </select>
            </label>
          )}

          {wearable && !unsold && !shop && (
            <div className="rounded-lg bg-neutral-100 px-4 py-3.5 text-sm">
              {diffs.length > 0 ? (
                <>
                  <p className="font-semibold">{size?.size} 사이즈와 내 치수</p>
                  <ul className="mt-1 flex flex-wrap gap-x-4 tabular-nums">
                    {diffs.map(({ part, label, diff }) => (
                      <li key={part}>
                        {label} {signed(diff)}
                      </li>
                    ))}
                  </ul>
                  <p className="mt-1 text-neutral-600">
                    +는 옷이 내 치수보다 크고, −는 작아요.
                  </p>
                </>
              ) : !size && !soldOut ? (
                <p>사이즈를 고르면 내 치수와 비교해 드려요.</p>
              ) : (
                <p>
                  <strong>핏 확인 불가</strong> ·{" "}
                  {!size?.measurements
                    ? "이 상품은 실측이 없어요."
                    : "비교할 내 치수가 없어요."}
                </p>
              )}
              <button
                type="button"
                className="mt-1 py-1 underline"
                onClick={() => {
                  setTab("size");
                  document.getElementById("tabs")?.scrollIntoView();
                }}
              >
                실측 보고 내 치수 넣기
              </button>
            </div>
          )}

          {size && (
            <div className="flex items-center justify-between gap-3 rounded-lg bg-neutral-100 px-4 py-3.5">
              <div className="text-sm">
                <p>{[color, size.size].filter(Boolean).join(" / ")}</p>
                <strong className="text-lg tabular-nums">
                  {won(price === null ? null : price * quantity)}
                </strong>
              </div>
              <div className="flex items-center rounded-lg border border-neutral-200 bg-white">
                <button
                  type="button"
                  aria-label="수량 줄이기"
                  className="size-11 text-xl disabled:text-neutral-400"
                  disabled={quantity <= 1}
                  onClick={() => setWanted(quantity - 1)}
                >
                  −
                </button>
                <span className="min-w-5 text-center font-semibold">
                  {quantity}
                </span>
                <button
                  type="button"
                  aria-label="수량 늘리기"
                  className="size-11 text-xl disabled:text-neutral-400"
                  disabled={quantity >= size.stock}
                  onClick={() => setWanted(quantity + 1)}
                >
                  +
                </button>
              </div>
            </div>
          )}
          <div>
            <div className="grid grid-cols-[3.5rem_1fr_1fr] gap-2">
              <HeartButton
                id={product.id}
                name={product.name}
                className="h-14 rounded-lg border border-neutral-300"
              />
              {shop ? (
                <a
                  href={shop.url}
                  target="_blank"
                  rel="noreferrer"
                  className={`${buttonStyle} col-span-2 flex items-center justify-center bg-neutral-900 text-white`}
                >
                  {shop.label}에서 보기
                </a>
              ) : unsold ? (
                <button
                  type="button"
                  className={`${buttonStyle} col-span-2`}
                  disabled
                >
                  가격 정보가 없어 살 수 없어요
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    className={buttonStyle}
                    disabled={soldOut || addToCart.isPending}
                    onClick={() => add()}
                  >
                    장바구니
                  </button>
                  <button
                    type="button"
                    className={`${buttonStyle} bg-neutral-900 text-white`}
                    disabled={soldOut || addToCart.isPending}
                    // 함께 담아 둔 상품이 있을 수 있어 장바구니에서 확인하고 주문한다
                    onClick={() => add(() => navigate("/cart"))}
                  >
                    {soldOut ? "품절" : "구매하기"}
                  </button>
                </>
              )}
            </div>
            <p role="status" className="mt-2 min-h-5 text-sm text-[#c81e5b]">
              {message || addToCart.error?.message}
              {addToCart.isSuccess && !message && (
                <span className="text-neutral-900">
                  장바구니에 담았어요.{" "}
                  <Link to="/cart" className="font-bold underline">
                    장바구니 보기
                  </Link>
                </span>
              )}
            </p>
          </div>
          {product.seller_name && (
            <p className="border-b border-neutral-200 pb-4">
              판매자 {product.seller_name}
            </p>
          )}
          {product.source && <SourceNote source={product.source} />}
        </div>
      </div>

      <div id="tabs" className="flex border-b border-neutral-200">
        {(
          [
            ["info", "상품정보"],
            ["size", "사이즈"],
          ] as const
        ).map(([key, name]) => (
          <button
            key={key}
            type="button"
            aria-pressed={tab === key}
            className="h-13 flex-1 border-b-2 border-transparent text-neutral-600 aria-pressed:border-neutral-900 aria-pressed:font-bold aria-pressed:text-neutral-900"
            onClick={() => setTab(key)}
          >
            {name}
          </button>
        ))}
      </div>

      {tab === "info" ? (
        <>
          <Info product={product} />
          <DetailImages product={product} />
        </>
      ) : (
        <div className="flex flex-col gap-6">
          {wearable && userId && (saved.isError || setup.isError) && (
            <p role="alert">내 치수를 불러오지 못했어요.</p>
          )}
          {/* 저장한 값을 받기 전에 폼을 만들면 빈 값으로 덮어쓸 수 있다 */}
          {wearable &&
            me.data !== undefined &&
            (!userId || (saved.data !== undefined && setup.data)) && (
              <MyForm
                key={`${userId}-${JSON.stringify(body)}`}
                body={body}
                signedIn={!!userId}
                setup={userId ? setup.data : undefined}
                pending={save.isPending}
                onSave={(values) =>
                  userId ? save.mutate(values) : setUnsaved(values)
                }
              />
            )}
          {save.isError && <p role="alert">내 치수를 저장하지 못했어요.</p>}
          <SizeTable product={product} body={body} />
        </div>
      )}
      <MadeWith product={product} />
    </div>
  );
}

/** 쇼핑몰의 상세 이미지. 긴 설명 그림도 있어 자르지 않고 이어서 보여 준다 */
function DetailImages({ product }: { product: Detail }) {
  const urls = product.detail_image_urls ?? [];
  if (urls.length === 0) return null;
  return (
    <section
      aria-label="상세 이미지"
      className="mx-auto flex w-full max-w-[720px] flex-col"
    >
      {urls.map((url, i) => (
        <img
          key={url}
          src={url}
          alt={`${product.name} 상세 이미지 ${i + 1}`}
          loading="lazy"
          className="w-full"
          // 쇼핑몰에서 지운 그림은 깨진 채로 두지 않는다
          onError={(event) => (event.currentTarget.hidden = true)}
        />
      ))}
    </section>
  );
}

/** 라이선스가 상품 화면에 보이라고 한 것: 출처, 라이선스, 고친 것 */
function SourceNote({ source }: { source: NonNullable<Detail["source"]> }) {
  const link = { target: "_blank", rel: "noreferrer", className: "underline" };
  return (
    <div className="flex flex-col gap-1 border-t border-neutral-200 pt-4 text-[13px] break-keep text-neutral-600">
      <p>
        상품 정보와 사진: {source.label}
        {source.license && (
          <>
            ,{" "}
            <a href={source.license_url} {...link}>
              {source.license}
            </a>
          </>
        )}
      </p>
      <p>{source.changes}</p>
      <p>
        {source.fetched_on}에 받았어요.{" "}
        <a href={source.url} {...link}>
          원본 상품
        </a>{" "}
        (지금은 없는 페이지일 수 있어요) ·{" "}
        <Link to="/sources" className="underline">
          출처 안내
        </Link>
      </p>
    </div>
  );
}

function Info({ product }: { product: Detail }) {
  const { category, color, fit, pattern, length, materials, moods } =
    product.attributes;
  const rows: [string, string | null | undefined][] = [
    ["카테고리", pageLabels[shelfOf(category)]],
    // 가상 상품과 화장품은 성별을 나누지 않는다
    [
      "성별",
      product.kind === "real" && worn.includes(category)
        ? genderLabels[product.gender]
        : null,
    ],
    ["색", color && colorLabels[color.name]],
    ["핏", fit && fitLabels[fit]],
    ["패턴", pattern && patternLabels[pattern]],
    ["기장", length && lengthLabels[length]],
    ["소재", materials.map((m) => materialLabels[m]).join(", ")],
    ["분위기", moods.map((m) => moodLabels[m]).join(", ")],
  ];
  return (
    <div className="flex flex-col gap-6">
      {product.description && <p>{product.description}</p>}
      <dl className="grid gap-x-8 md:grid-cols-2">
        {rows
          .filter(([, value]) => value)
          .map(([name, value]) => (
            <div
              key={name}
              className="flex min-h-12 items-center border-b border-neutral-200"
            >
              <dt className="w-24 text-neutral-600">{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
      </dl>
    </div>
  );
}

export function MyForm({
  body,
  signedIn,
  setup,
  pending,
  submitLabel = signedIn ? "저장하고 비교하기" : "비교하기",
  onSave,
}: {
  body: MyMeasurements | null | undefined;
  signedIn: boolean;
  setup: TryonSetup | undefined;
  pending: boolean;
  submitLabel?: string;
  onSave: (values: MyMeasurements | null) => void;
}) {
  // 로그인하지 않으면 저장하지 않으니 동의도 받지 않는다
  const ask = !!setup && !consentOf(setup, "body").agreed;
  const [ok, setOk] = useState(false);

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    onSave(
      Object.fromEntries(
        bodyParts.map(({ part }) => [part, Number(form.get(part)) || null]),
      ),
    );
  }
  const filled = bodyParts.some(({ part }) => body?.[part] != null);

  return (
    <form
      aria-label="내 치수"
      className="flex flex-col gap-4 rounded-[10px] bg-neutral-100 p-5 md:p-7"
      onSubmit={onSubmit}
    >
      <div>
        <h2 className="font-bold">내 치수 (cm)</h2>
        <p className="text-sm text-neutral-600">
          아는 것만 넣어 주세요.{" "}
          {signedIn
            ? "저장하면 나만 볼 수 있어요."
            : "로그인하지 않으면 저장하지 않고 이 화면에서만 써요."}
        </p>
      </div>
      <div className="grid grid-cols-2 gap-2.5 md:grid-cols-5">
        {bodyParts.map(({ part, label }) => (
          <label
            key={part}
            className="flex flex-col gap-1.5 text-sm font-semibold"
          >
            {label}
            <input
              name={part}
              type="number"
              inputMode="decimal"
              min={10}
              max={250}
              step={0.1}
              defaultValue={body?.[part] ?? ""}
              className="h-12 w-full rounded-lg border border-neutral-300 bg-white px-3.5 font-normal"
            />
          </label>
        ))}
      </div>
      {ask && (
        <Consent setup={setup} kind="body" checked={ok} onChange={setOk} />
      )}
      <div className="flex gap-2">
        <button
          type="submit"
          className={`${buttonStyle} flex-1 bg-neutral-900 text-white`}
          disabled={pending || (ask && !ok)}
        >
          {submitLabel}
        </button>
        {filled && (
          <button
            type="button"
            className={`${buttonStyle} bg-white px-5`}
            disabled={pending}
            onClick={() => onSave(null)}
          >
            지우기
          </button>
        )}
      </div>
    </form>
  );
}

function SizeTable({
  product,
  body,
}: {
  product: Detail;
  body: MyMeasurements | null | undefined;
}) {
  const shown = columns.filter(([part]) =>
    product.sizes.some((s) => s.measurements?.[part] != null),
  );
  return (
    <div className="overflow-x-auto">
      {shown.length === 0 && (
        <p className="mb-2 text-sm">이 상품은 실측이 없어요.</p>
      )}
      <table className="w-full text-center text-sm whitespace-nowrap tabular-nums">
        <thead>
          <tr className="border-b border-neutral-300">
            <th scope="col" className="p-2">
              사이즈
            </th>
            {shown.map(([part, name]) => (
              <th key={part} scope="col" className="p-2">
                {name}
              </th>
            ))}
            <th scope="col" className="p-2">
              재고
            </th>
          </tr>
        </thead>
        <tbody>
          {product.sizes.map((s) => {
            const diffs = compare(s.measurements, body);
            return (
              <tr key={s.size} className="border-b border-neutral-200">
                <th scope="row" className="p-2">
                  {s.size}
                </th>
                {shown.map(([part]) => {
                  const diff = diffs.find((d) => d.part === part)?.diff;
                  return (
                    <td key={part} className="p-2">
                      {s.measurements?.[part] ?? "-"}
                      {diff !== undefined && (
                        <span className="block text-xs text-[#c81e5b]">
                          {signed(diff)}
                        </span>
                      )}
                    </td>
                  );
                })}
                <td className="p-2">{s.stock === 0 ? "품절" : s.stock}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {shown.length > 0 && (
        <p className="mt-2 text-sm text-neutral-600">
          옷을 평평하게 놓고 잰 값(cm)이에요. 가슴·허리·엉덩이·허벅지는 단면이라
          2배 해서 내 둘레와 비교해요.
        </p>
      )}
    </div>
  );
}
