import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { LoadMore } from "./LoadMore";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("끝이 보이면 누르지 않아도 다음 장을 부르고, 실패하면 버튼만 둔다", () => {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      callback: IntersectionObserverCallback;
      constructor(callback: IntersectionObserverCallback) {
        this.callback = callback;
      }
      observe() {
        this.callback(
          [{ isIntersecting: true } as IntersectionObserverEntry],
          this as unknown as IntersectionObserver,
        );
      }
      disconnect() {}
    },
  );
  const fetchNextPage = vi.fn();
  const pages = {
    hasNextPage: true,
    isFetchingNextPage: false,
    isFetchNextPageError: false,
    isPlaceholderData: false,
    fetchNextPage,
  };
  const view = render(<LoadMore pages={pages} />);
  expect(fetchNextPage).toHaveBeenCalledTimes(1);

  view.rerender(<LoadMore pages={{ ...pages, isFetchNextPageError: true }} />);
  expect(screen.getByRole("button", { name: "더 보기" })).toBeTruthy();
  expect(fetchNextPage).toHaveBeenCalledTimes(1);
});
