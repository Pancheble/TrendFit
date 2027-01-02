import { Link } from "react-router";
import { menuFor } from "./menu";
import { useSide } from "./side";

/** 전체 카테고리. 왼쪽은 대분류, 오른쪽은 대분류마다 소분류 두 줄 */
export function Categories() {
  const sections = [
    ...menuFor(useSide()).map((s) => ({
      ...s,
      to: `/products?menu=${s.id}`,
      subs: s.subs.map((sub) => ({ ...sub, to: `/products?menu=${sub.id}` })),
    })),
    { id: "beauty", label: "뷰티", to: "/products?category=beauty", subs: [] },
  ];
  return (
    <main className="mx-auto grid max-w-[1080px] grid-cols-[96px_minmax(0,1fr)] gap-4 px-4 py-5 pb-24 md:grid-cols-[208px_minmax(0,1fr)] md:gap-10 md:py-8">
      <h1 className="sr-only">카테고리</h1>
      <nav aria-label="대분류 바로가기" className="self-start bg-neutral-100">
        {sections.map((section) => (
          <a
            key={section.id}
            href={`#category-${section.id}`}
            className="flex min-h-14 items-center px-3 text-sm text-neutral-700"
          >
            {section.label}
          </a>
        ))}
      </nav>
      <div className="flex min-w-0 flex-col gap-10">
        {sections.map((section) => (
          <section
            key={section.id}
            id={`category-${section.id}`}
            className="scroll-mt-44"
          >
            <h2>
              <Link
                to={section.to}
                className="flex min-h-12 items-center justify-between text-xl font-extrabold"
              >
                {section.label}
                <span aria-hidden="true">›</span>
              </Link>
            </h2>
            <ul className="grid grid-cols-2 gap-x-5">
              {section.subs.map((sub) => (
                <li key={sub.id}>
                  <Link
                    to={sub.to}
                    className="flex min-h-14 items-center justify-between gap-2 border-b border-neutral-200"
                  >
                    {sub.label}
                    <span aria-hidden="true" className="text-neutral-400">
                      ›
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </main>
  );
}
