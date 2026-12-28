import { expect, test } from "vitest";
import { evidenceText, tasteText } from "./evidence";

test("한 행동을 조사까지 맞는 한 문장으로 말한다", () => {
  const wish = { kind: "wish", slot: "bottom", before: null } as const;

  expect(evidenceText({ ...wish, after: "남색 슬랙스" })).toBe(
    "남색 슬랙스를 찜했어요",
  );
  expect(evidenceText({ ...wish, after: "데님 팬츠 3" })).toBe(
    "데님 팬츠 3을 찜했어요",
  );
  expect(
    evidenceText({
      ...wish,
      kind: "purchase",
      after: "울 코트 2",
      attributes: ["color", "material"],
    }),
  ).toBe("색·소재가 같은 울 코트 2를 샀어요");
});

test("칸을 바꾼 것은 버린 것과 함께 말하고, 헤어는 스타일 이름으로 말한다", () => {
  const swap = { kind: "swap", slot: "hair", after: "bob" } as const;

  expect(evidenceText({ ...swap, before: "long_wave" })).toBe(
    "물결 웨이브 대신 단발을 골랐어요",
  );
  expect(evidenceText({ ...swap, before: null })).toBe("단발을 골랐어요");
});

test("재킷에 맞춘 추천은 어느 재킷인지 말한다", () => {
  expect(
    evidenceText({
      kind: "jacket",
      slot: "outer",
      after: "레더 블랙 블루종",
      before: null,
      attributes: [],
    }),
  ).toBe("저장한 레더 블랙 블루종에 맞춰 골랐어요");
});

test("취향은 고른 값과 버린 값을 나눠 말한다", () => {
  const navy = { attribute: "color", value: "navy" } as const;
  const wool = { attribute: "material", value: "wool" } as const;
  const black = { attribute: "color", value: "black" } as const;

  expect(tasteText({ chosen: [navy, wool], dropped: [] })).toBe("남색·울");
  expect(tasteText({ chosen: [navy], dropped: [black] })).toBe(
    "검정 말고 남색",
  );
  expect(tasteText({ chosen: [], dropped: [wool] })).toBe("울 말고");
});
