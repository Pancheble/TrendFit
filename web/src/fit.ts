import type { components } from "./api/schema";

export type Measurements = components["schemas"]["Measurements"];
export type MyMeasurements = components["schemas"]["MyMeasurements"];
export type BodyPart = keyof MyMeasurements;

// times: 실측에 곱하면 몸의 값과 견줄 수 있다. 단면은 둘레의 절반이라 2배 한다
export const bodyParts: { part: BodyPart; label: string; times: 1 | 2 }[] = [
  { part: "shoulder", label: "어깨너비", times: 1 },
  { part: "chest", label: "가슴둘레", times: 2 },
  { part: "waist", label: "허리둘레", times: 2 },
  { part: "hip", label: "엉덩이둘레", times: 2 },
  { part: "thigh", label: "허벅지둘레", times: 2 },
];

/** 옷에서 몸을 뺀 값(cm). 양수면 옷이 그만큼 크다. 비교할 것이 없으면 비어 있다 */
export function compare(
  garment: Measurements | null | undefined,
  body: MyMeasurements | null | undefined,
) {
  return bodyParts.flatMap(({ part, label, times }) => {
    const size = garment?.[part];
    const mine = body?.[part];
    if (size == null || mine == null) return [];
    return [{ part, label, diff: Math.round((size * times - mine) * 10) / 10 }];
  });
}

export function signed(diff: number) {
  return `${diff > 0 ? "+" : ""}${diff}cm`;
}
