// 말로 찾기. 읽은 조건은 칩으로 보여 주고, 고친 조건은 주소에 둔다
import {
  keepPreviousData,
  useInfiniteQuery,
  useQuery,
} from "@tanstack/react-query";
import type { ReactNode } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router";
import { api, type Conditions, type SearchQuery } from "./api/client";
import {
  colorLabels,
  fitLabels,
  lengthLabels,
  materialLabels,
  moodLabels,
  pageLabels,
  patternLabels,
  typeLabels,
} from "./labels";
import {
  Chip,
  Chips,
  counts,
  known,
  outlineButton,
  price,
  priceBands,
  ProductCard,
  swatches,
} from "./ProductList";

export const LONGEST = 200; // 서버가 받는 글자 수(server/app/search/reader.py)

const sortLabels = {
  relevance: "잘 맞는 순",
  popular: "인기순",
  price_asc: "낮은 가격순",
  discount: "할인율순",
  price_desc: "높은 가격순",
} satisfies Record<NonNullable<SearchQuery["sort"]>, string>;

/** 값을 여럿 고를 수 있는 조건. 앞의 셋은 꼭 지키고 나머지는 순서에만 쓴다 */
export const choices = {
  categories: ["카테고리", pageLabels],
  kinds: ["종류", typeLabels],
  colors: ["색", colorLabels],
  fits: ["핏", fitLabels],
  patterns: ["패턴", patternLabels],
  lengths: ["기장", lengthLabels],
  materials: ["소재", materialLabels],
  moods: ["분위기", moodLabels],
} satisfies Partial<Record<keyof Conditions, [string, Record<string, string>]>>;

type Choice = keyof typeof choices;
export const choiceNames = Object.keys(choices) as Choice[];

/** 예전 주소의 분류는 지금 이름으로 읽는다 */
const renamed = (value: string) =>
  value === "skincare" || value === "haircare" ? "beauty" : value;

/** 주소에 적힌 조건. 모르는 값은 버린다 */
function fromUrl(params: URLSearchParams): Conditions {
  const lists = Object.fromEntries(
    choiceNames.map((name) => [
      name,
      [...new Set(params.getAll(name).map(renamed))].filter((value) =>
        known<string>(choices[name][1], value),
      ),
    ]),
  ) as Pick<Conditions, Choice>;
  return {
    ...lists,
    min_price: price(params.get("min_price")) ?? null,
    max_price: price(params.get("max_price")) ?? null,
    text: (params.get("text") ?? "").slice(0, LONGEST),
  };
}

export const nothing = fromUrl(new URLSearchParams());

/** 조건을 고친다. 한쪽만 고쳐서 가격 범위가 뒤집히면 고친 쪽을 믿는다 */
export function settle(
  before: Conditions,
  change: Partial<Conditions>,
): Conditions {
  const next = { ...before, ...change };
  if (
    next.min_price !== null &&
    next.max_price !== null &&
    next.min_price > next.max_price
  ) {
    if ("max_price" in change) next.min_price = null;
    else next.max_price = null;
  }
  return next;
}

/** 비어 있는 조건은 보내지 않는다 */
function filled(conditions: Conditions): Partial<SearchQuery> {
  return Object.fromEntries(
    Object.entries(conditions).filter(
      ([, value]) =>
        value !== null && value !== "" && !(Array.isArray(value) && !value[0]),
    ),
  );
}

export function SearchBox() {
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  const q =
    pathname === "/search" ? (new URLSearchParams(search).get("q") ?? "") : "";
  return (
    <form
      role="search"
      className="order-last flex h-11 w-full items-center rounded-lg bg-neutral-100 pl-3.5 md:order-none md:-mt-1 md:max-w-[500px] md:flex-1"
      onSubmit={(event) => {
        event.preventDefault();
        const said = String(new FormData(event.currentTarget).get("q")).trim();
        if (said) navigate(`/search?${new URLSearchParams({ q: said })}`);
      }}
    >
      <input
        key={q}
        name="q"
        type="search"
        aria-label="검색"
        placeholder="상품, 브랜드, 코디 검색"
        autoComplete="off"
        maxLength={LONGEST}
        defaultValue={q}
        className="h-full min-w-0 flex-1 bg-transparent text-base md:text-[15px]"
      />
      <button
        type="submit"
        aria-label="찾기"
        className="grid h-11 w-11 flex-none place-items-center"
      >
        <svg
          viewBox="0 0 24 24"
          width="22"
          height="22"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinecap="round"
          aria-hidden="true"
        >
          <circle cx="11" cy="11" r="6.5" />
          <path d="m16 16 4.5 4.5" />
        </svg>
      </button>
    </form>
  );
}

export function Search() {
  const [params, setParams] = useSearchParams();
  const q = (params.get("q") ?? "").trim().slice(0, LONGEST);
  // 칩을 고친 뒤에는 다시 읽지 않는다. 고친 것이 되돌아가지 않게
  const edited = params.has("edited");

  const read = useQuery({
    queryKey: ["search-conditions", q],
    enabled: !!q && !edited,
    staleTime: Infinity,
    retry: false,
    queryFn: async () => {
      const { data } = await api.GET("/api/search/conditions", {
        params: { query: { q } },
      });
      if (!data) throw new Error("찾는 말을 읽지 못했어요");
      return data;
    },
  });
  const failed = !edited && (read.isError || !!read.data?.failed);
  const conditions: Conditions | undefined = edited
    ? fromUrl(params)
    : read.isError || !q
      ? { ...nothing, text: q }
      : (read.data?.conditions as Conditions | undefined);

  const brand = params.get("brand") ?? undefined;
  const inStock = params.get("in_stock") === "true";
  const sort = known(sortLabels, params.get("sort")) ?? "relevance";
  const query: SearchQuery = {
    ...(conditions && filled(conditions)),
    brand,
    in_stock: inStock || undefined,
    sort,
  };
  const empty = !!conditions && !Object.keys(filled(conditions)).length;

  const found = useInfiniteQuery({
    queryKey: ["search", query],
    enabled: !!conditions && !empty,
    retry: 1,
    queryFn: async ({ pageParam }) => {
      const { data } = await api.GET("/api/search", {
        params: { query: { ...query, offset: pageParam } },
      });
      if (!data) throw new Error("검색하지 못했어요");
      return data;
    },
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((sum, page) => sum + page.items.length, 0);
      return last.items.length && loaded < last.total ? loaded : undefined;
    },
    placeholderData: keepPreviousData,
  });
  const first = empty || found.isError ? undefined : found.data?.pages[0];
  const items = first && found.data?.pages.flatMap((page) => page.items);

  /** 조건을 고친다. 고친 뒤의 조건을 모두 주소에 적는다 */
  function edit(
    change: Partial<Conditions>,
    others: Record<string, null> = {},
  ) {
    const next = settle(conditions ?? nothing, change);
    const url = new URLSearchParams({ q, edited: "1" });
    for (const key of ["brand", "in_stock", "sort"]) {
      const value = params.get(key);
      if (value && !(key in others)) url.set(key, value);
    }
    for (const [key, value] of Object.entries(filled(next))) {
      for (const one of [value].flat()) url.append(key, String(one));
    }
    setParams(url);
  }

  function update(key: string, value: string | undefined) {
    const next = new URLSearchParams(params);
    if (value === undefined) next.delete(key);
    else next.set(key, value);
    setParams(next);
  }

  const bands = [["전체"] as (typeof priceBands)[number], ...priceBands].map(
    ([name, min = null, max = null]) => ({
      name,
      on: conditions?.min_price === min && conditions.max_price === max,
      go: () => edit({ min_price: min, max_price: max }),
    }),
  );
  const brandNames = [
    ...new Set([brand ?? [], first?.brands ?? []].flat()),
  ].map((name) => ({
    name,
    on: brand === name,
    go: () => update("brand", name),
  }));
  const brands = [
    { name: "전체", on: !brand, go: () => update("brand", undefined) },
    ...brandNames,
  ];
  const loosen = !!(
    brand ||
    inStock ||
    conditions?.colors.length ||
    conditions?.min_price ||
    conditions?.max_price
  );

  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-5 px-4 py-5 md:gap-7 md:py-8">
      <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
        <h1 className="text-2xl font-extrabold tracking-tight break-keep [overflow-wrap:anywhere] md:text-[32px]">
          {q ? `'${q}' 검색 결과` : "검색"}
        </h1>
        {first && (
          <span role="status" className="text-[15px] text-neutral-600">
            {first.capped ? "맞는 상품이 많아 앞쪽만 보여줘요 · " : ""}
            {counts(first)}
          </span>
        )}
      </div>

      {conditions && !empty && (
        <section aria-label="이해한 조건" className="flex flex-col gap-2">
          {failed ? (
            <p role="status" className="text-sm">
              조건을 읽지 못해서 적은 말 그대로 단어로 찾았어요.
            </p>
          ) : (
            <>
              <h2 className="flex flex-wrap items-center gap-2 text-[15px] font-bold">
                이렇게 이해했어요
                {read.data?.sample !== false && (
                  <span className="rounded bg-neutral-100 px-1.5 py-1 text-[11px] leading-none font-semibold text-neutral-600">
                    예시
                  </span>
                )}
              </h2>
              {read.data?.sample !== false && (
                <p className="text-sm break-keep text-neutral-600">
                  아직 AI가 아니라 정해 둔 낱말과 가격만 읽는 예시예요. 틀리면
                  칩을 고쳐 주세요.
                </p>
              )}
            </>
          )}
          <ConditionChips
            key={JSON.stringify(conditions)}
            conditions={conditions}
            edit={edit}
          />
          <p className="text-sm break-keep text-neutral-600">
            카테고리, 종류, 색, 가격은 꼭 지키고 나머지는 잘 맞을수록 앞에
            보여줘요.
          </p>
          {!edited && !!read.data?.ignored.length && (
            <p className="text-sm break-keep">
              이 말은 아직 조건으로 쓰지 못했어요:{" "}
              {read.data.ignored.map((said) => `'${said}'`).join(", ")}
            </p>
          )}
          {first?.loose && first.total > 0 && (
            <p className="text-sm break-keep">
              '{conditions.text}'에 꼭 맞는 상품은 없어서 나머지 조건으로
              찾았어요.
            </p>
          )}
        </section>
      )}

      <div className="md:grid md:grid-cols-[200px_minmax(0,1fr)] md:items-start md:gap-8">
        <aside className="hidden flex-col gap-5 md:flex">
          <Side title="가격">
            {bands.map((band) => (
              <Radio key={band.name} {...band} />
            ))}
          </Side>
          <Side title="브랜드">
            {brands.map((one) => (
              <Radio key={one.name} {...one} />
            ))}
          </Side>
          <Side title="색">
            <div className="grid grid-cols-4 gap-x-1 gap-y-3 pt-1">
              {Object.entries(colorLabels).map(([value, name]) => {
                const color = value as keyof typeof colorLabels;
                const on = !!conditions?.colors.includes(color);
                return (
                  <button
                    key={color}
                    type="button"
                    aria-pressed={on}
                    className="flex min-h-16 flex-col items-center gap-1.5 py-1 text-xs aria-pressed:font-bold"
                    onClick={() =>
                      edit({
                        colors: on
                          ? conditions!.colors.filter((one) => one !== color)
                          : [...(conditions?.colors ?? []), color],
                      })
                    }
                  >
                    <span
                      aria-hidden="true"
                      className={`size-8 rounded-lg border border-neutral-300 outline-2 outline-offset-2 ${on ? "outline-neutral-900" : "outline-transparent"}`}
                      style={{ background: swatches[color] }}
                    />
                    {name}
                  </button>
                );
              })}
            </div>
          </Side>
        </aside>

        <div className="flex min-w-0 flex-col gap-4 md:gap-6">
          <Chips label="가격" className="md:hidden">
            {bands.map(({ name, on, go }) => (
              <Chip key={name} pressed={on} onClick={go}>
                {name}
              </Chip>
            ))}
          </Chips>
          {brandNames.length > 0 && (
            <Chips label="브랜드" className="md:hidden">
              {brands.map(({ name, on, go }) => (
                <Chip key={name} pressed={on} onClick={go}>
                  {name}
                </Chip>
              ))}
            </Chips>
          )}
          <div className="flex items-center justify-between gap-3">
            <Chip
              pressed={inStock}
              onClick={() => update("in_stock", inStock ? undefined : "true")}
            >
              품절 빼기
            </Chip>
            <label className="flex items-center gap-2 text-sm text-neutral-600">
              정렬
              <select
                className="h-11 rounded-xl border border-neutral-300 bg-white px-3 text-neutral-900"
                value={sort}
                onChange={({ target }) =>
                  update(
                    "sort",
                    target.value === "relevance" ? undefined : target.value,
                  )
                }
              >
                {Object.entries(sortLabels).map(([key, name]) => (
                  <option key={key} value={key}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {empty && (
            <p className="py-12 text-center text-lg font-bold">
              찾고 싶은 말을 넣어 주세요
            </p>
          )}
          {!empty && !first && !found.isError && (
            <p role="status">찾는 중이에요</p>
          )}
          {!empty && found.isError && (
            <div role="alert" className="flex flex-col items-start gap-3">
              <p>지금은 검색할 수 없어요. 잠시 뒤에 다시 해 주세요.</p>
              <button
                type="button"
                className={outlineButton}
                onClick={() => found.refetch()}
              >
                다시 찾기
              </button>
            </div>
          )}
          {first?.total === 0 && (
            <div className="flex flex-col items-center gap-5 py-10 text-center md:py-16">
              <strong className="text-lg">찾는 상품이 없어요</strong>
              <p className="text-[15px] break-keep text-neutral-600">
                다른 말로 찾거나 조건을 풀어 보세요
              </p>
              {loosen && (
                <button
                  type="button"
                  className={outlineButton}
                  onClick={() =>
                    edit(
                      { min_price: null, max_price: null, colors: [] },
                      { brand: null, in_stock: null },
                    )
                  }
                >
                  가격, 색, 브랜드 풀기
                </button>
              )}
            </div>
          )}
          <ul className="flex flex-col gap-4 md:grid md:grid-cols-4 md:gap-x-0.5 md:gap-y-7">
            {items?.map((product, i) => (
              <ProductCard
                key={product.id}
                product={product}
                clicked={{ from: "search", position: i + 1 }}
                // 휴대폰에서는 사진을 왼쪽에 둔 한 줄이다
                className="max-md:[&>a]:flex max-md:[&>a]:items-center max-md:[&>a]:gap-2 max-md:[&>a]:pr-11 max-md:[&>a>div:last-child]:min-w-0 max-md:[&>a>div:last-child]:flex-1 max-md:[&>button]:top-1/2 max-md:[&>button]:-translate-y-1/2"
                imageClassName="max-md:size-[104px] max-md:flex-none max-md:rounded-md md:aspect-[5/6]"
              />
            ))}
          </ul>
          {!empty && found.hasNextPage && (
            <button
              type="button"
              className={`${outlineButton} self-center`}
              disabled={found.isFetchingNextPage}
              onClick={() => found.fetchNextPage()}
            >
              더 보기
            </button>
          )}
        </div>
      </div>
    </main>
  );
}

export function ConditionChips({
  conditions,
  edit,
}: {
  conditions: Conditions;
  edit: (change: Partial<Conditions>) => void;
}) {
  return (
    <ul className="flex flex-wrap gap-2">
      {choiceNames.flatMap((name) => {
        const [label, labels] = choices[name];
        const values: string[] = conditions[name];
        return values.map((value) => (
          <Pill
            key={name + value}
            name={known<string>(labels, value) ? labels[value as never] : value}
            onRemove={() =>
              edit({ [name]: values.filter((one) => one !== value) })
            }
          >
            <select
              aria-label={`${label} 고치기`}
              className="h-11 cursor-pointer rounded-full bg-transparent pl-3 font-semibold"
              value={value}
              onChange={({ target }) =>
                edit({
                  [name]: values.map((one) =>
                    one === value ? target.value : one,
                  ),
                })
              }
            >
              {Object.entries(labels)
                .filter(
                  ([one]) =>
                    one === value || (!values.includes(one) && one !== "lip"),
                )
                .map(([one, text]) => (
                  <option key={one} value={one}>
                    {text}
                  </option>
                ))}
            </select>
          </Pill>
        ));
      })}
      {(
        [
          ["min_price", "이상"],
          ["max_price", "이하"],
        ] as const
      ).map(([name, word]) => {
        const amount = conditions[name];
        return (
          amount !== null && (
            <Pill
              key={name}
              name={`${amount.toLocaleString("ko-KR")}원 ${word}`}
              onRemove={() => edit({ [name]: null })}
            >
              <Typed
                label={`가격 ${word} 고치기`}
                value={amount.toLocaleString("ko-KR")}
                numeric
                onSave={(typed) => {
                  const next = price(typed.replace(/[,\s원]/g, ""));
                  if (next === undefined) return false;
                  edit({ [name]: next });
                  return true;
                }}
              />
              원 {word}
            </Pill>
          )
        );
      })}
      {conditions.text && (
        <Pill
          name={`단어 ${conditions.text}`}
          onRemove={() => edit({ text: "" })}
        >
          <span className="pl-4 font-normal text-neutral-600">단어</span>
          <Typed
            label="단어 고치기"
            value={conditions.text}
            onSave={(typed) => {
              edit({ text: typed });
              return true;
            }}
          />
        </Pill>
      )}
    </ul>
  );
}

export function Pill({
  name,
  onRemove,
  children,
}: {
  name: string;
  onRemove: () => void;
  children: ReactNode;
}) {
  return (
    <li className="flex h-11 max-w-full items-center rounded-full bg-neutral-100 text-sm font-semibold">
      {children}
      <button
        type="button"
        aria-label={`${name} 빼기`}
        className="grid size-11 flex-none place-items-center rounded-full text-lg leading-none text-neutral-600"
        onClick={onRemove}
      >
        <span aria-hidden="true">×</span>
      </button>
    </li>
  );
}

/** 칩 안에서 고쳐 쓰는 칸. Enter를 누르거나 다른 곳을 누르면 반영한다 */
function Typed({
  label,
  value,
  numeric = false,
  onSave,
}: {
  label: string;
  value: string;
  numeric?: boolean;
  /** 쓸 수 없는 값이면 false. 전 값으로 되돌린다 */
  onSave: (typed: string) => boolean;
}) {
  return (
    <input
      aria-label={label}
      defaultValue={value}
      inputMode={numeric ? "numeric" : undefined}
      maxLength={numeric ? 12 : LONGEST}
      className={`field-sizing-content h-11 max-w-[60vw] min-w-8 rounded-full bg-transparent underline decoration-neutral-400 underline-offset-4 ${numeric ? "pr-0.5 pl-4 text-right" : "px-2"}`}
      onKeyDown={(event) => {
        if (event.key === "Enter" && !event.nativeEvent.isComposing)
          event.currentTarget.blur();
      }}
      onBlur={({ target }) => {
        const typed = target.value.trim();
        if (typed !== value && !onSave(typed)) target.value = value;
      }}
    />
  );
}

function Side({ title, children }: { title: string; children: ReactNode }) {
  return (
    <fieldset className="border-b border-neutral-200 pb-4 last:border-0">
      <legend className="pb-1.5 text-[15px] font-bold">{title}</legend>
      {children}
    </fieldset>
  );
}

function Radio({
  name,
  on,
  go,
}: {
  name: string;
  on: boolean;
  go: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={on}
      className="flex min-h-11 w-full items-center gap-2.5 text-left text-[15px] aria-pressed:font-bold"
      onClick={go}
    >
      <span
        aria-hidden="true"
        className={`size-[18px] flex-none rounded-full ${on ? "border-[6px] border-neutral-900" : "border-[1.5px] border-neutral-400"}`}
      />
      {name}
    </button>
  );
}
