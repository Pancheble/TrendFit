import { Link, Outlet, useLocation } from "react-router";
import { Account } from "./Account";
import { pageLabels } from "./labels";
import { navCategories } from "./ProductList";
import { SearchBox } from "./Search";
import { TryOnStatus } from "./TryOn";
import { Heart } from "./wish";

// 아직 화면이 없는 메뉴는 만들 때 붙인다
const tabs: [string, string][] = [
  ["/ranking", "랭킹"],
  ["/sale", "세일"],
  ["/new", "신상"],
  ...navCategories.map((category): [string, string] => [
    `/products?category=${category}`,
    pageLabels[category],
  ]),
  ["/trends", "트렌드"],
  ["/outfits", "코디"],
  ["/chat", "AI 추천"],
];

const iconLink =
  "flex h-9 flex-none items-center gap-1.5 px-1 text-sm font-medium";

export function Layout() {
  const { pathname, search } = useLocation();
  const category = new URLSearchParams(search).get("category");
  const current =
    pathname === "/products" && category
      ? `${pathname}?category=${category}`
      : pathname;

  return (
    <div className="text-[#16171b]">
      <header className="border-b border-neutral-200">
        <div className="mx-auto flex max-w-[1080px] flex-wrap items-start justify-between gap-2 px-3 pt-3 min-[360px]:gap-3 min-[360px]:px-4 md:flex-nowrap md:gap-6">
          <Link
            to="/"
            className="text-xl font-extrabold tracking-tight min-[360px]:text-2xl"
          >
            TrendFit
          </Link>
          <SearchBox />
          <div className="flex items-start md:gap-3">
            <Link
              to="/categories"
              className="flex-none py-1.5 text-sm font-medium"
            >
              카테고리
            </Link>
            <Link to="/wishlist" aria-label="찜" className={iconLink}>
              <Heart stroke="currentColor" />
              <span className="hidden md:inline">찜</span>
            </Link>
            <Link to="/cart" aria-label="장바구니" className={iconLink}>
              <svg
                viewBox="0 0 24 24"
                width="24"
                height="24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.7"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M5 8h14l1 12.5H4L5 8ZM8.5 10V7a3.5 3.5 0 0 1 7 0v3" />
              </svg>
              <span className="hidden md:inline">장바구니</span>
            </Link>
            <Link to="/profile" aria-label="스타일 프로필" className={iconLink}>
              <svg
                viewBox="0 0 24 24"
                width="24"
                height="24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.7"
                strokeLinecap="round"
                aria-hidden="true"
              >
                <circle cx="12" cy="8" r="4" />
                <path d="M4.5 20.5a7.5 7.5 0 0 1 15 0" />
              </svg>
              <span className="hidden md:inline">프로필</span>
            </Link>
            <Account />
          </div>
        </div>
        <nav
          aria-label="주요 메뉴"
          className="mx-auto flex max-w-[1080px] gap-5 overflow-x-auto px-4 [scrollbar-width:none]"
        >
          {tabs.map(([to, name]) => (
            <Link
              key={to}
              to={to}
              aria-current={current === to ? "page" : undefined}
              className="flex h-11 flex-none items-center border-b-2 border-transparent text-[15px] font-medium text-neutral-700 aria-[current=page]:border-neutral-900 aria-[current=page]:font-bold aria-[current=page]:text-neutral-900"
            >
              {name}
            </Link>
          ))}
        </nav>
      </header>
      <Outlet />
      <TryOnStatus />
    </div>
  );
}
