import { expect, test } from "vitest";
import { compare } from "./fit";

const garment = {
  shoulder: 45,
  chest: 52,
  waist: 36.5,
  hip: 48,
  thigh: 30,
  length: 70,
};

test("단면은 2배 해서 둘레와 견주고 어깨너비는 그대로 견준다", () => {
  const body = { shoulder: 43, chest: 96, waist: 76, hip: 96, thigh: 55 };

  expect(compare(garment, body).map((r) => [r.part, r.diff])).toEqual([
    ["shoulder", 2],
    ["chest", 8],
    ["waist", -3],
    ["hip", 0],
    ["thigh", 5],
  ]);
});

test("실측이나 내 치수가 없거나 겹치는 부위가 없으면 비교하지 않는다", () => {
  expect(compare(null, { chest: 96 })).toEqual([]);
  expect(compare(garment, null)).toEqual([]);
  expect(compare({ length: 70, chest: null }, { chest: 96 })).toEqual([]);
});
