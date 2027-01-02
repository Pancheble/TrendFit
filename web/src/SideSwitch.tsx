import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { sideLabels } from "./labels";
import { menuFor, type Side } from "./menu";
import { setSide, useSide } from "./side";

const choices: Side[] = [undefined, "male", "female"];

/**
 * 상품을 보는 화면의 메뉴 줄 오른쪽 끝. 좁은 자리라 버튼 하나를 누르면 목록이 열린다.
 * 운영체제의 선택 창은 화면과 따로 놀아서 직접 그린다
 */
export function SideSwitch() {
  const side = useSide();
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const menu = new URLSearchParams(search).get("menu");
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const name = (choice: Side) => (choice ? sideLabels[choice] : "남녀 전체");

  // 바깥을 누르면 닫는다
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);

  function pick(next: Side) {
    setOpen(false);
    trigger.current?.focus();
    setSide(next);
    // 새로 고른 쪽에 없는 칸(남성의 스커트 등)에 남지 않는다
    const there = menuFor(next).some(
      (s) => s.id === menu || s.subs.some((sub) => sub.id === menu),
    );
    if (menu && !there) navigate(pathname);
    window.scrollTo({ top: 0 });
  }

  return (
    <div
      ref={root}
      className="relative mr-4 flex-none"
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        setOpen(false);
        trigger.current?.focus();
      }}
      onBlur={(event) => {
        // 키보드로 목록을 벗어나면 닫는다
        const next = event.relatedTarget;
        if (next && !event.currentTarget.contains(next)) setOpen(false);
      }}
    >
      {/* 누르는 곳은 44px, 보이는 테두리는 그보다 작게 둔다 */}
      <button
        ref={trigger}
        type="button"
        aria-label={`남녀 선택: ${name(side)}`}
        aria-expanded={open}
        className="group flex h-11 items-center"
        onClick={() => setOpen(!open)}
      >
        <span className="flex h-8 items-center gap-1 rounded-full border border-neutral-300 pr-2.5 pl-3 text-[13px] font-bold group-aria-expanded:border-neutral-900">
          {name(side)}
          <svg
            viewBox="0 0 24 24"
            width="14"
            height="14"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
            className="group-aria-expanded:rotate-180"
          >
            <path d="m6 9 6 6 6-6" />
          </svg>
        </span>
      </button>
      {open && (
        <ul
          aria-label="남녀 선택"
          className="absolute top-full right-0 z-40 w-36 rounded-xl border border-neutral-200 bg-white p-1 shadow-lg"
        >
          {choices.map((choice) => (
            <li key={choice ?? "all"}>
              <button
                type="button"
                aria-pressed={side === choice}
                className="flex h-11 w-full items-center justify-between rounded-lg px-3 text-sm text-neutral-700 hover:bg-neutral-100 aria-pressed:font-bold aria-pressed:text-neutral-900"
                onClick={() => pick(choice)}
              >
                {name(choice)}
                {side === choice && <span aria-hidden="true">✓</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
