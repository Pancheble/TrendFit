import { Link } from "react-router";
import { pageLabels } from "./labels";
import { navCategories } from "./ProductList";

export function Categories() {
  return (
    <main className="mx-auto max-w-[1080px] px-4 py-5 md:py-8">
      <h1 className="mb-4 text-2xl font-extrabold tracking-tight md:text-[32px]">
        카테고리
      </h1>
      <ul className="grid gap-x-5 border-t-2 border-neutral-900 md:grid-cols-3">
        {navCategories.map((category) => (
          <li key={category}>
            <Link
              to={`/products?category=${category}`}
              className="flex min-h-12 items-center justify-between border-b border-neutral-200"
            >
              {pageLabels[category]}
              <span aria-hidden="true">›</span>
            </Link>
          </li>
        ))}
      </ul>
    </main>
  );
}
