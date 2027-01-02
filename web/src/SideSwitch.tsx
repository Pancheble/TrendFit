import { useLocation, useNavigate } from "react-router";
import { sideLabels } from "./labels";
import { menuFor, type Side } from "./menu";
import { setSide, useSide } from "./side";

const choices: Side[] = [undefined, "male", "female"];

/** 상품을 보는 화면의 오른쪽 아래. 전체, 남성, 여성 */
export function SideSwitch() {
  const side = useSide();
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const menu = new URLSearchParams(search).get("menu");

  function pick(next: Side) {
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
      role="group"
      aria-label="남녀 선택"
      className="fixed right-4 bottom-4 z-20 flex rounded-full border border-neutral-200 bg-white/95 p-1 shadow-lg md:right-5 md:bottom-5"
    >
      {choices.map((choice) => (
        <button
          key={choice ?? "all"}
          type="button"
          aria-pressed={side === choice}
          className="h-11 rounded-full px-5 text-sm font-bold aria-pressed:bg-neutral-900 aria-pressed:text-white"
          onClick={() => pick(choice)}
        >
          {choice ? sideLabels[choice] : "전체"}
        </button>
      ))}
    </div>
  );
}
