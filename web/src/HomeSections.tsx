// 홈에서 모두에게 같은 구역. 내용이 없는 구역은 부르는 쪽(Home.tsx)이 숨긴다
import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { fetchMe } from "./Account";
import type { Clicked, Product, Storefront } from "./api/client";
import { josa } from "./evidence";
import { typeLabels } from "./labels";
import { totalOf, unpriced, won } from "./LookCart";
import { Cover } from "./Outfits";
import {
  badge,
  Chip,
  Chips,
  Price,
  priceBands,
  ProductCard,
} from "./ProductList";
import { RankedAt } from "./Ranking";
import { useStartTryOn } from "./TryOn";
import { HeartButton } from "./wish";

type TrendyLook = Storefront["looks"][number];

const clicked = (i: number): Clicked => ({
  from: "home_popular",
  position: i + 1,
});

const query = (values: [string, string | number | null][]) =>
  new URLSearchParams(
    values.flatMap(([key, value]) =>
      value === null || value === "" ? [] : [[key, String(value)]],
    ),
  );

/** 종류를 정해 둔 검색. 주소의 조건을 그대로 쓰게 edited를 붙인다 */
const searchFor = (said: string, kinds: string[], word = "") =>
  `/search?${query([
    ["q", said],
    ["edited", 1],
    ...kinds.map((kind): [string, string] => ["kinds", kind]),
    ["text", word],
  ])}`;

export function Section({
  title,
  note,
  more,
  children,
}: {
  title: string;
  note?: ReactNode;
  more?: string;
  children: ReactNode;
}) {
  return (
    <section className="flex min-w-0 flex-col gap-4">
      <div className="flex flex-col gap-1.5">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-xl font-bold tracking-tight">{title}</h2>
          {more && (
            <Link
              to={more}
              aria-label={`${title} 전체보기`}
              className="-my-2 flex min-h-11 flex-none items-center text-sm text-neutral-700"
            >
              전체보기 ›
            </Link>
          )}
        </div>
        {note}
      </div>
      {children}
    </section>
  );
}

const small = "text-sm break-keep text-neutral-600";

/** 배너에 쓰는 종류. 상품이 있는 것만 말하고 보인다 */
const onBanner: Record<string, string> = {
  coat: "코트",
  jacket: "레더",
  knit: "니트",
};

export function Banner({
  store: { winter, shortcuts, looks },
}: {
  store: Storefront;
}) {
  const shown = Object.keys(onBanner).flatMap(
    (kind) => shortcuts.find((one) => one.kind === kind) ?? [],
  );
  return (
    <Link
      to={looks.length ? "/outfits" : "/products"}
      className="relative flex min-h-72 min-w-0 flex-1 flex-col justify-end overflow-hidden rounded-2xl bg-[#d9dee5] p-6 md:min-h-[430px] md:p-10"
    >
      {/* 등록된 상품의 사진이다. 사람이 입은 사진은 만들지 않는다 */}
      <span
        aria-hidden="true"
        className="absolute inset-y-5 right-5 flex w-[62%] items-start gap-2 md:inset-y-8 md:right-8 md:w-[58%] md:gap-3"
      >
        {shown.map(({ kind, image_url }, i) => (
          <img
            key={kind}
            src={image_url}
            alt=""
            className={`aspect-[3/4] min-w-0 flex-1 rounded-xl object-cover ${i % 2 ? "mt-6 md:mt-14" : ""}`}
          />
        ))}
      </span>
      <span className="relative text-[26px] leading-tight font-extrabold tracking-tight md:text-[38px]">
        {winter ? "겨울 옷장," : "내 옷장,"}
        <br />한 벌씩 채우기
      </span>
      {shown.length > 0 && (
        <span className="relative pt-2 text-[15px]">
          {shown.map(({ kind }) => onBanner[kind]).join(", ")}를 한 번에
        </span>
      )}
    </Link>
  );
}

export function TopRanking({ store }: { store: Storefront }) {
  return (
    <div className="min-w-0 md:w-[318px] md:flex-none">
      <Section
        title="랭킹"
        more="/ranking"
        note={store.ranked_at && <RankedAt at={store.ranked_at} />}
      >
        <ol className="flex flex-col gap-1.5">
          {store.ranking.map((product, i) => (
            <li key={product.id}>
              <Link
                to={`/products/${product.id}`}
                state={clicked(i)}
                className="flex items-center gap-3 hover:opacity-80"
              >
                <span className="w-5 flex-none text-center text-lg font-extrabold text-[#c81e5b]">
                  {i + 1}
                  <span className="sr-only">위</span>
                </span>
                <Photo product={product} className="size-14 rounded-lg" />
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="truncate text-sm">{product.name}</span>
                  <Price product={product} compact />
                </span>
              </Link>
            </li>
          ))}
        </ol>
      </Section>
    </div>
  );
}

function Photo({
  product,
  className,
}: {
  product: Pick<Product, "image_url">;
  className: string;
}) {
  return (
    <span
      className={`block flex-none overflow-hidden bg-[#e6e9ee] ${className}`}
    >
      {product.image_url && (
        <img
          src={product.image_url}
          alt=""
          loading="lazy"
          className="size-full object-cover"
        />
      )}
    </span>
  );
}

export function Shortcuts({ items }: { items: Storefront["shortcuts"] }) {
  return (
    <nav aria-label="종류 바로가기">
      <ul className="-mx-4 flex gap-1.5 overflow-x-auto px-4 [scrollbar-width:none] md:mx-0 md:flex-wrap md:px-0">
        {items.map(({ name, kind, word, image_url }) => (
          <li key={name} className="flex-none">
            <Link
              to={searchFor(name, [kind], word)}
              className="flex h-11 items-center gap-1.5 rounded-full border border-neutral-200 pr-3 pl-1 text-[13px] font-semibold"
            >
              <Photo product={{ image_url }} className="size-9 rounded-full" />
              {name}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/** 저장된 코디는 그 화면으로, 지금 만든 코디는 그 상품을 모두 고정한 만들기 화면으로 */
const lookPath = ({ id, items }: TrendyLook) =>
  id
    ? `/outfits/${id}`
    : `/outfits/make?${items.map((item) => `pin=${item.id}`).join("&")}`;

/** 어느 유행하는 옷이 들었는지. 사진에서 늘어난 것과 검색으로 판정한 것을 나눠 말한다 */
function reasonOf({ trends }: TrendyLook) {
  const say = (photo: boolean, end: string) => {
    const names = trends.filter((t) => t.photo === photo).map((t) => t.name);
    return names.length ? [`${josa(names.join(", "), "이", "가")} ${end}`] : [];
  };
  return [
    ...say(true, "작년보다 코디 사진에 많이 보여요"),
    ...say(false, "요즘 유행이에요"),
  ].join(". ");
}

export function Looks({ looks }: { looks: Storefront["looks"] }) {
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const navigate = useNavigate();
  const tryOn = useStartTryOn();
  const [main, ...others] = looks;
  if (!main) return null;
  const { id, name, items, total, trends } = main;
  const trendy = trends.length > 0;
  const dark =
    "flex h-12 flex-none items-center rounded-lg bg-neutral-900 px-5 text-[15px] font-bold text-white disabled:bg-neutral-400";

  return (
    <Section
      title={trendy ? "지금 뜨는 코디" : "코디"}
      more={id ? "/outfits" : "/trends"}
      note={
        trendy && (
          <p className={small}>
            유행을 분석해서 뜨는 옷이 들어간 코디를 골랐어요
          </p>
        )
      }
    >
      <div className="grid gap-6 md:grid-cols-[37fr_60fr] md:gap-8">
        <Link to={lookPath(main)} aria-label={`${name} 보기`}>
          <Cover
            outfit={main}
            className="aspect-[4/5] md:aspect-auto md:h-full md:min-h-[580px]"
          />
        </Link>
        <div className="flex min-w-0 flex-col gap-4">
          <div className="flex flex-col gap-1.5 border-b border-neutral-200 pb-4">
            {trendy && (
              <p className="text-[13px] font-bold text-[#c81e5b]">
                뜨는 옷 · {trends.map((t) => t.name).join(", ")}
              </p>
            )}
            <h3 className="text-2xl font-extrabold tracking-tight break-keep md:text-[28px]">
              {name}
            </h3>
            {trendy && <p className={small}>{reasonOf(main)}</p>}
          </div>
          <ul className="flex flex-col gap-2.5 border-b border-neutral-200 pb-4">
            {items.map((product, i) => (
              <li key={product.id}>
                <Link
                  to={`/products/${product.id}`}
                  state={clicked(i)}
                  className="flex items-center gap-3 text-sm hover:opacity-80"
                >
                  <Photo product={product} className="size-11 rounded-md" />
                  <span className="min-w-0 flex-1 truncate">
                    {product.name}
                  </span>
                  <span
                    className={`flex-none tabular-nums ${product.price === null ? "text-neutral-600" : "font-bold"}`}
                  >
                    {won(product.price)}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
          <div className="flex items-center justify-between gap-3">
            <p className="text-xl font-extrabold tabular-nums">
              {totalOf(items, total)}
              <span className="text-sm font-normal text-neutral-600">
                {unpriced(items)}
              </span>
            </p>
            {id ? (
              <button
                type="button"
                className={dark}
                disabled={tryOn.isPending}
                onClick={() => {
                  if (me.data === null)
                    navigate("/login", { state: { from: lookPath(main) } });
                  else tryOn.mutate(id);
                }}
              >
                입어 보기
              </button>
            ) : (
              <Link to={lookPath(main)} className={dark}>
                코디 보기
              </Link>
            )}
          </div>
          {tryOn.error && (
            <p role="alert" className="text-sm text-[#c81e5b]">
              {tryOn.error.message}
            </p>
          )}
          {others.length > 0 && (
            <div className="flex flex-col gap-3 pt-3">
              <h3 className="font-bold">
                {others.every((look) => look.trends.length)
                  ? "함께 뜨는 코디"
                  : "다른 코디"}
              </h3>
              <ul className="grid grid-cols-3 gap-3 md:gap-8">
                {others.map((look) => (
                  <li key={lookPath(look)} className="min-w-0">
                    <Link
                      to={lookPath(look)}
                      className="flex flex-col gap-1 hover:opacity-80"
                    >
                      <Cover outfit={look} className="aspect-[2/3]" />
                      <span className="pt-1 text-sm font-semibold break-keep">
                        {look.name}
                      </span>
                      <span className="text-[13px] text-neutral-600 tabular-nums">
                        {totalOf(look.items, look.total)}
                        {unpriced(look.items)}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </Section>
  );
}

/** 랭킹에 들지 않은 상품까지 인기 있다고 하지 않는다 */
const orderNote = ({ items, ranked }: { items: Product[]; ranked: number }) =>
  ranked < items.length && (
    <p className={small}>
      {ranked
        ? "랭킹에 든 상품부터, 나머지는 새로 들어온 순서로 보여 드려요"
        : "새로 들어온 순서로 보여 드려요"}
    </p>
  );

export function Bands({ bands }: { bands: Storefront["bands"] }) {
  const [picked, setPicked] = useState<string>();
  const named = bands.map((band) => ({
    ...band,
    name: priceBands.find(
      ([, min = null, max = null]) =>
        min === band.min_price && max === band.max_price,
    )![0],
  }));
  const band = named.find(({ name }) => name === picked) ?? named[0]!;
  return (
    <Section
      title={
        bands.some(({ ranked }) => ranked) ? "가격대별 BEST" : "가격대별 상품"
      }
      more={`/products?${query([
        ["min_price", band.min_price],
        ["max_price", band.max_price],
      ])}`}
      note={orderNote(band)}
    >
      <Chips label="가격대">
        {named.map(({ name }) => (
          <Chip
            key={name}
            pressed={band.name === name}
            onClick={() => setPicked(name)}
          >
            {name}
          </Chip>
        ))}
      </Chips>
      <ul className="-mx-4 grid grid-cols-2 gap-x-0.5 gap-y-5 min-[480px]:grid-cols-3 md:mx-0 md:grid-cols-6">
        {band.items.map((product, i) => (
          <ProductCard
            key={product.id}
            product={product}
            clicked={clicked(i)}
            compact
          />
        ))}
      </ul>
    </Section>
  );
}

export function Outers({
  outers: { items, kinds },
}: {
  outers: Storefront["outers"];
}) {
  const winter = kinds.length > 0;
  const brands = [...new Set(items.flatMap((p) => p.brand ?? []))].slice(0, 3);
  return (
    <Section
      title={winter ? "겨울 아우터 모음" : "아우터 모음"}
      more={
        winter ? searchFor("겨울 아우터", kinds) : "/products?category=outer"
      }
    >
      <div className="grid gap-5 md:grid-cols-[2fr_3fr]">
        <div className="flex min-h-40 flex-col justify-end gap-2 rounded-2xl bg-[#dde1e9] p-6 md:p-8">
          <p className="text-2xl leading-tight font-extrabold tracking-tight">
            {winter ? "추운 날 입는" : "하나씩 골라 보는"}
            <br />
            {winter ? "겨울 아우터" : "아우터"}
          </p>
          <p className="text-sm break-keep">
            {brands.length
              ? brands.join(" · ")
              : kinds.map((kind) => typeLabels[kind]).join(" · ")}
          </p>
        </div>
        <ul className="grid gap-x-5 gap-y-3 sm:grid-cols-2">
          {items.map((product, i) => (
            <li key={product.id} className="flex min-w-0 items-center gap-1">
              <Link
                to={`/products/${product.id}`}
                state={clicked(i)}
                className="flex min-w-0 flex-1 items-start gap-3 hover:opacity-80"
              >
                <Photo product={product} className="size-26 rounded-lg" />
                <span className="flex min-w-0 flex-col items-start gap-1 pt-1.5">
                  {product.brand && (
                    <span className="text-[13px] font-bold">
                      {product.brand}
                    </span>
                  )}
                  <span className="w-full truncate text-sm text-neutral-700">
                    {product.name}
                  </span>
                  <Price product={product} compact />
                  <Left product={product} />
                </span>
              </Link>
              <HeartButton
                id={product.id}
                name={product.name}
                className="size-11 flex-none"
              />
            </li>
          ))}
        </ul>
      </div>
    </Section>
  );
}

/** 실제 상품은 재고를 모르니 품절이라고 하지 않는다 */
function Left({ product: { kind, price, stock } }: { product: Product }) {
  if (kind === "real" || price === null || stock > 3) return null;
  return <span className={badge}>{stock ? `남은 수량 ${stock}` : "품절"}</span>;
}

export function Beauty({ beauty }: { beauty: Storefront["beauty"] }) {
  return (
    <Section
      title={beauty.ranked ? "요즘 많이 찾는 뷰티" : "뷰티"}
      more="/products?category=beauty"
      note={orderNote(beauty)}
    >
      <ul className="-mx-4 grid grid-cols-3 gap-x-0.5 gap-y-5 md:mx-0 md:grid-cols-7">
        {beauty.items.map((product, i) => (
          <ProductCard
            key={product.id}
            product={product}
            clicked={clicked(i)}
            compact
          />
        ))}
      </ul>
    </Section>
  );
}
