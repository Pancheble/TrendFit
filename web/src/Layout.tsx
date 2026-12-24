import { Link, Outlet, useLocation } from "react-router";
import { Account } from "./Account";
import { pageLabels } from "./labels";
import { navCategories } from "./ProductList";

// 아직 화면이 없는 메뉴(검색, 랭킹, 찜, 장바구니 등)는 만들 때 붙인다
const tabs: [string, string][] = [
  ["/sale", "세일"],
  ["/new", "신상"],
  ...navCategories.map((category): [string, string] => [
    `/products?category=${category}`,
    pageLabels[category],
  ]),
];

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
        <div className="mx-auto flex max-w-[1080px] items-start justify-between gap-3 px-4 pt-3">
          <Link
            to="/products"
            className="text-2xl font-extrabold tracking-tight"
          >
            TrendFit
          </Link>
          <div className="flex items-start gap-3">
            <Link
              to="/categories"
              className="flex-none py-1.5 text-sm font-medium"
            >
              카테고리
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
    </div>
  );
}
