import type { Product } from "./api/client";

// 마지막으로 본 상품. 이 탭에만 두고, 로그아웃하면 지운다
const KEY = "last-seen";
type Seen = Pick<Product, "id" | "name" | "image_url">;

export function rememberSeen({ id, name, image_url }: Seen) {
  sessionStorage.setItem(KEY, JSON.stringify({ id, name, image_url }));
}

export function lastSeen(): Seen | null {
  return JSON.parse(sessionStorage.getItem(KEY) ?? "null");
}

export const forgetSeen = () => sessionStorage.removeItem(KEY);
