// 목록 끝이 가까워지면 다음 장을 알아서 부른다
import { useEffect, useRef } from "react";

type Pages = {
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  isFetchNextPageError: boolean;
  isPlaceholderData: boolean;
  fetchNextPage: () => unknown;
};

const button =
  "min-h-11 self-center rounded-lg border border-neutral-300 px-4 text-sm";

export function LoadMore({ pages }: { pages: Pages }) {
  const end = useRef<HTMLDivElement>(null);
  const {
    hasNextPage,
    isFetchingNextPage,
    isFetchNextPageError,
    isPlaceholderData,
    fetchNextPage,
  } = pages;
  // 지원하지 않는 브라우저와, 실패해서 스스로 다시 부르지 않을 때는 버튼으로 부른다
  const auto =
    typeof IntersectionObserver !== "undefined" && !isFetchNextPageError;
  // 불러오는 동안에는 지켜보지 않는다. 끝난 뒤에도 끝이 보이면 이어서 부른다
  const watching =
    auto && hasNextPage && !isFetchingNextPage && !isPlaceholderData;

  useEffect(() => {
    if (!watching || !end.current) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (!entries.some((entry) => entry.isIntersecting)) return;
        observer.disconnect();
        fetchNextPage();
      },
      { rootMargin: "600px" },
    );
    observer.observe(end.current);
    return () => observer.disconnect();
  }, [watching, fetchNextPage]);

  if (!hasNextPage) return null;
  if (!auto)
    return (
      <button
        type="button"
        className={button}
        disabled={isFetchingNextPage}
        onClick={() => fetchNextPage()}
      >
        더 보기
      </button>
    );
  return (
    <div ref={end} className="flex min-h-11 items-center justify-center">
      {isFetchingNextPage && <p role="status">더 불러오는 중이에요</p>}
    </div>
  );
}
