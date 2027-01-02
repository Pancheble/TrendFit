import type { ReactNode } from "react";
import { Link, Outlet, useLocation } from "react-router";
import { Account } from "./Account";
import { shelfOf } from "./labels";
import { findMenu, menuFor, sectionOfCategory } from "./menu";
import { SearchBox } from "./Search";
import { lastSeen } from "./seen";
import { useSide } from "./side";
import { SideSwitch } from "./SideSwitch";
import { TryOnStatus } from "./TryOn";
import { Heart } from "./wish";

// 상품 종류는 아래 줄(카테고리)에서 고른다
const tabs: [string, string][] = [
  ["/", "추천"],
  ["/ranking", "랭킹"],
  ["/sale", "세일"],
  ["/new", "신상"],
  ["/trends", "트렌드"],
  ["/outfits", "코디"],
  ["/chat", "AI 검색"],
];

/** 남녀를 골라 보는 화면 */
const sided = /^\/($|(products|categories|ranking|new|sale)$|brands\/[^/]+$)/;

/** 가로로 넘겨 보는 메뉴 한 줄. [주소, 이름, 지금 여기인지] */
function Row({
  label,
  items,
  className,
}: {
  label: string;
  items: [string, string, boolean][];
  className: string;
}) {
  return (
    <nav aria-label={label} className={className}>
      <div className="mx-auto flex max-w-[1080px] gap-6 overflow-x-auto px-4 [scrollbar-width:none]">
        {items.map(([to, name, here]) => (
          <Link
            key={to}
            to={to}
            aria-current={here ? "page" : undefined}
            className="flex h-11 flex-none items-center border-b-2 border-transparent text-[15px] font-medium text-neutral-700 aria-[current=page]:border-neutral-900 aria-[current=page]:font-bold aria-[current=page]:text-neutral-900"
          >
            {name}
          </Link>
        ))}
      </div>
    </nav>
  );
}

function Icon({ children }: { children: ReactNode }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width="24"
      height="24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  );
}

const icons: [string, string, ReactNode][] = [
  [
    "/categories",
    "카테고리",
    <Icon>
      <path d="M4 6.5h16M4 12h16M4 17.5h16" />
    </Icon>,
  ],
  ["/wishlist", "찜", <Heart stroke="currentColor" />],
  [
    "/profile",
    "내 정보",
    <Icon>
      <circle cx="12" cy="8" r="4" />
      <path d="M4.5 20.5a7.5 7.5 0 0 1 15 0" />
    </Icon>,
  ],
  [
    "/cart",
    "장바구니",
    <Icon>
      <path d="M5 8h14l1 12.5H4L5 8ZM8.5 10V7a3.5 3.5 0 0 1 7 0v3" />
    </Icon>,
  ],
];

export function Layout() {
  const { pathname, search } = useLocation();
  const side = useSide();
  const params = new URLSearchParams(search);
  // 분류 줄은 랭킹에만 있다
  const ranking = pathname === "/ranking";
  const category = ranking ? shelfOf(params.get("category") ?? "") : "";
  const menu = ranking ? findMenu(params.get("menu"), side) : undefined;
  const section = menu?.section ?? sectionOfCategory[category];
  const sections = menuFor(side);
  const subs = sections.find((s) => s.id === section)?.subs;

  return (
    <div className="flex min-h-dvh flex-col text-[#16171b]">
      {/* 좁은 화면에서는 메뉴 줄만 위에 붙는다. 머리글이 화면을 많이 가려서다 */}
      <header className="contents bg-white md:sticky md:top-0 md:z-30 md:block md:border-b md:border-neutral-200">
        <div className="mx-auto flex w-full max-w-[1080px] flex-wrap items-center justify-between gap-x-2 gap-y-2.5 px-4 pt-3 md:flex-nowrap md:gap-6">
          <Link
            to="/"
            className="text-xl font-extrabold tracking-tight min-[360px]:text-2xl"
          >
            TrendFit
          </Link>
          <SearchBox />
          <div className="flex flex-none items-center gap-0.5 md:ml-auto md:gap-3">
            {icons.map(([to, name, icon]) => (
              <Link
                key={to}
                to={to}
                aria-label={name}
                className="flex h-11 flex-none items-center gap-1.5 px-1 text-[13px] font-semibold"
              >
                {icon}
                <span className="hidden md:inline">{name}</span>
              </Link>
            ))}
            <Account />
          </div>
        </div>
        <div className="border-neutral-200 bg-white max-md:sticky max-md:top-0 max-md:z-30 max-md:border-b">
          <Row
            label="주요 메뉴"
            className=""
            items={tabs.map(([to, name]) => [to, name, pathname === to])}
          />
          {ranking && (
            <Row
              label="카테고리"
              className="border-t border-neutral-200"
              items={[
                ["/ranking", "전체", !section && !category],
                ...sections.map((s): [string, string, boolean] => [
                  `/ranking?menu=${s.id}`,
                  s.label,
                  section === s.id,
                ]),
                ["/ranking?category=beauty", "뷰티", category === "beauty"],
              ]}
            />
          )}
          {subs && (
            <Row
              label="소분류"
              className="border-t border-neutral-200 bg-neutral-100"
              items={[
                [`/ranking?menu=${section}`, "전체", menu?.value === section],
                ...subs.map((sub): [string, string, boolean] => [
                  `/ranking?menu=${sub.id}`,
                  sub.label,
                  menu?.value === sub.id,
                ]),
              ]}
            />
          )}
        </div>
      </header>
      <div className="flex-1">
        <Outlet />
      </div>
      <Footer />
      {pathname === "/" && <Quick />}
      {sided.test(pathname) && <SideSwitch />}
      <TryOnStatus />
    </div>
  );
}

function Footer() {
  return (
    <footer className="mt-10 bg-[#f4f5f7]">
      <div className="mx-auto flex max-w-[1080px] flex-wrap items-center justify-between gap-x-6 gap-y-3 px-4 pt-9 pb-24 text-[13px] text-neutral-600 md:pb-9">
        <span className="text-base font-extrabold tracking-tight text-neutral-900">
          TrendFit
        </span>
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          <Link to="/sources" className="underline">
            출처 안내
          </Link>
          {/* 아직 화면이 없다. 만들면 링크로 바꾼다 */}
          <span>이용약관</span>
          <span>개인정보 처리방침</span>
          <span>입점 문의</span>
          <span>고객센터</span>
          <span>(준비 중)</span>
        </div>
      </div>
    </footer>
  );
}

const square = "grid size-12 place-items-center rounded-xl shadow-md";

/** 홈의 오른쪽 아래 버튼. 좁은 화면에서는 상품을 가리지 않게 둘만 둔다 */
function Quick() {
  const seen = lastSeen();
  return (
    <div
      role="group"
      aria-label="바로가기"
      className="fixed right-4 bottom-20 z-20 flex flex-col items-center gap-2 md:right-5 md:bottom-23"
    >
      {seen && (
        <Link
          to={`/products/${seen.id}`}
          aria-label={`최근 본 상품 ${seen.name}`}
          className={`${square} overflow-hidden border-2 border-white bg-[#ccd2dc] max-md:hidden`}
        >
          {seen.image_url && (
            <img
              src={seen.image_url}
              alt=""
              className="size-full object-cover"
            />
          )}
        </Link>
      )}
      <Link
        to="/products"
        aria-label="전체 상품"
        className={`${square} bg-neutral-900 text-sm font-bold text-white max-md:hidden`}
      >
        전체
      </Link>
      <button
        type="button"
        aria-label="맨 위로"
        className={`${square} border border-neutral-100 bg-white`}
        onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
      >
        <Icon>
          <path d="m6 14.5 6-6 6 6" />
        </Icon>
      </button>
      <Link
        to="/chat"
        className="flex size-15 flex-col items-center justify-center gap-0.5 rounded-xl bg-neutral-900 text-[11px] font-bold text-white shadow-md"
      >
        <Icon>
          <path d="M12 4.5c.8 4.7 2.8 6.7 7.5 7.5-4.7.8-6.7 2.8-7.5 7.5-.8-4.7-2.8-6.7-7.5-7.5 4.7-.8 6.7-2.8 7.5-7.5Z" />
        </Icon>
        AI 검색
      </Link>
    </div>
  );
}
