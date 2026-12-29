import { expect, test } from "vitest";
import { totalOf, unpriced } from "./LookCart";

test("가격을 하나도 모르면 0원이라 하지 않는다", () => {
  const none = [{ price: null }, { price: null }];
  expect(totalOf(none, 0) + unpriced(none)).toBe("가격 정보 없음");
  const some = [{ price: null }, { price: 1000 }];
  expect(totalOf(some, 1000) + unpriced(some)).toBe(
    "1,000원 · 가격 정보 없는 상품 1개 빼고",
  );
});
