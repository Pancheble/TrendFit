import type { Reason, Remembered } from "./api/client";
import {
  attributeLabels,
  colorLabels,
  fitLabels,
  hairLabels,
  lengthLabels,
  materialLabels,
  moodLabels,
  patternLabels,
} from "./labels";

type Attribute = Reason["attributes"][number];

const valueLabels: Record<Attribute, Record<string, string>> = {
  color: colorLabels,
  fit: fitLabels,
  pattern: patternLabels,
  length: lengthLabels,
  material: materialLabels,
  mood: moodLabels,
  style: hairLabels,
};

/** 받침이 있으면 앞의 조사, 없으면 뒤의 조사를 붙인다. 상품 이름은 숫자로 끝나기도 한다 */
export function josa(word: string, withFinal: string, without: string) {
  const last = word.at(-1) ?? "";
  const code = last.charCodeAt(0) - 0xac00;
  const final =
    code >= 0 && code < 11172 ? code % 28 > 0 : /[013678]/.test(last);
  return word + (final ? withFinal : without);
}

/** 근거 하나를 한 문장으로. 추천의 근거면 그 상품과 같은 속성도 말한다 */
export function evidenceText({
  kind,
  slot,
  after,
  before,
  attributes = [],
}: Pick<Reason, "kind" | "slot" | "after" | "before"> &
  Partial<Pick<Reason, "attributes">>) {
  const name = (value: string) =>
    slot === "hair" ? (valueLabels.style[value] ?? value) : value;
  const same = attributes.map((a) => attributeLabels[a]).join("·");
  const goods = josa(name(after), "을", "를");
  const object = same ? `${josa(same, "이", "가")} 같은 ${goods}` : goods;
  switch (kind) {
    case "view":
      return `${object} 봤어요`;
    case "wish":
      return `${object} 찜했어요`;
    case "cart_add":
      return `${object} 장바구니에 담았어요`;
    case "purchase":
      return `${object} 샀어요`;
    case "swap":
      return before
        ? `${name(before)} 대신 ${object} 골랐어요`
        : `${object} 골랐어요`;
    case "jacket":
      return `저장한 ${after}에 맞춰 골랐어요`;
  }
}

/** 유행하는 키워드 때문에 앞에 나온 상품 */
export function trendText(keyword: string) {
  return `${josa(keyword, "이", "가")} 유행이라 골랐어요`;
}

/** 기억한 취향을 짧은 말로. 칸 바꾸기에서 버린 쪽은 "말고"로 말한다 */
export function tasteText({
  chosen,
  dropped,
}: Pick<Remembered, "chosen" | "dropped">) {
  const words = (tastes: Remembered["chosen"]) =>
    tastes.map((t) => valueLabels[t.attribute][t.value] ?? t.value).join("·");
  return [dropped.length > 0 && `${words(dropped)} 말고`, words(chosen)]
    .filter(Boolean)
    .join(" ");
}
