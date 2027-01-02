import { useSyncExternalStore } from "react";
import type { Side } from "./menu";

// 이 브라우저에 남긴다. 회원의 추천 설정(내 정보)과는 따로다
const KEY = "trendfit.side";
const listeners = new Set<() => void>();

function read(): Side {
  const value = localStorage.getItem(KEY);
  return value === "male" || value === "female" ? value : undefined;
}

export function setSide(side: Side) {
  if (side) localStorage.setItem(KEY, side);
  else localStorage.removeItem(KEY);
  listeners.forEach((listener) => listener());
}

/** 메뉴와 상품 목록에서 보는 옷. 고르면 화면이 새 목록을 다시 불러온다 */
export function useSide(): Side {
  return useSyncExternalStore((listener) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  }, read);
}
