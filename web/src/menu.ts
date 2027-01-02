import type { ClothesFor } from "./api/client";

/** 고르지 않으면 남녀를 가리지 않는다 */
export type Side = ClothesFor | undefined;

type Sub = {
  id: string;
  label: string;
  /** 남녀가 같은 칸을 다르게 부를 때 */
  male?: string;
  only?: ClothesFor;
};
type Section = { id: string; label: string; only?: ClothesFor; subs: Sub[] };

// id는 서버(server/app/catalog/menu.py)와 같아야 한다. 뷰티는 여기 없이 따로 간다
const sections: Section[] = [
  {
    id: "top",
    label: "상의",
    subs: [
      { id: "hoodie", label: "후드" },
      { id: "sweatshirt", label: "맨투맨" },
      { id: "knit", label: "니트" },
      { id: "shirt", label: "셔츠" },
      { id: "blouse", label: "블라우스", only: "female" },
      { id: "longsleeve", label: "긴소매 티셔츠" },
      { id: "shortsleeve", label: "반소매 티셔츠" },
      { id: "sleeveless", label: "민소매" },
      { id: "vest", label: "조끼" },
    ],
  },
  {
    id: "pants",
    label: "바지",
    subs: [
      { id: "denim", label: "데님 팬츠" },
      { id: "slacks", label: "슬랙스" },
      { id: "cotton", label: "코튼/기타 팬츠" },
      { id: "shorts", label: "숏팬츠" },
    ],
  },
  {
    id: "skirt",
    label: "스커트",
    only: "female",
    subs: [
      { id: "mini", label: "미니 스커트" },
      { id: "midi", label: "미디/롱 스커트" },
    ],
  },
  {
    id: "dress",
    label: "원피스/세트",
    only: "female",
    subs: [
      { id: "mini", label: "미니 원피스" },
      { id: "midi", label: "미디 원피스" },
      { id: "long", label: "롱 원피스" },
      { id: "jumpsuit", label: "점프수트" },
      { id: "twopiece", label: "투피스" },
    ],
  },
  {
    id: "outer",
    label: "아우터",
    subs: [
      { id: "jacket", label: "재킷" },
      { id: "coat", label: "코트" },
      { id: "puffer", label: "패딩" },
      { id: "cardigan", label: "가디건" },
      { id: "zipup", label: "집업/점퍼" },
      { id: "windbreaker", label: "바람막이" },
      { id: "field", label: "야상" },
      { id: "fleece", label: "플리스" },
      { id: "mustang", label: "무스탕/퍼" },
    ],
  },
  {
    id: "training",
    label: "트레이닝",
    subs: [
      { id: "pants", label: "트레이닝 팬츠" },
      { id: "set", label: "트레이닝 세트" },
      { id: "leggings", label: "레깅스", only: "female" },
    ],
  },
  {
    id: "shoes",
    label: "신발",
    subs: [
      { id: "sneakers", label: "스니커즈" },
      { id: "boots", label: "워커/부츠" },
      { id: "loafers", label: "플랫/로퍼", male: "로퍼" },
      { id: "dress", label: "구두", only: "male" },
      { id: "heels", label: "힐", only: "female" },
      { id: "mules", label: "블로퍼/뮬", only: "female" },
      { id: "sandals", label: "샌들" },
      { id: "slippers", label: "슬리퍼/쪼리" },
    ],
  },
  {
    id: "bag",
    label: "가방",
    subs: [
      { id: "backpack", label: "백팩" },
      { id: "cross", label: "크로스백" },
      { id: "shoulder", label: "숄더백" },
      { id: "tote", label: "토트백" },
      { id: "eco", label: "에코백" },
      { id: "clutch", label: "클러치" },
      { id: "pouch", label: "파우치" },
      { id: "carrier", label: "캐리어" },
    ],
  },
  {
    id: "acc",
    label: "패션잡화",
    subs: [
      { id: "hat", label: "모자" },
      { id: "muffler", label: "머플러/스카프" },
      { id: "gloves", label: "장갑" },
      { id: "belt", label: "벨트" },
      { id: "eyewear", label: "아이웨어" },
      { id: "wallet", label: "지갑" },
      { id: "socks", label: "양말/스타킹", male: "양말" },
    ],
  },
  {
    id: "jewelry",
    label: "주얼리",
    subs: [
      { id: "necklace", label: "목걸이" },
      { id: "earring", label: "귀걸이" },
      { id: "ring", label: "반지" },
      { id: "bracelet", label: "팔찌" },
    ],
  },
];

const shown = (item: { only?: ClothesFor }, side: Side) =>
  !side || !item.only || item.only === side;

/** 고른 쪽에 보일 메뉴. 값은 주소의 menu에 쓰는 "top", "top.hoodie"다 */
export function menuFor(side: Side) {
  return sections
    .filter((section) => shown(section, side))
    .map(({ id, label, subs }) => ({
      id,
      label,
      subs: subs
        .filter((sub) => shown(sub, side))
        .map((sub) => ({
          id: `${id}.${sub.id}`,
          label: (side === "male" && sub.male) || sub.label,
        })),
    }));
}

/** 주소의 menu 값. 모르는 값이면 undefined다 */
export function findMenu(value: string | null, side: Side) {
  const section = menuFor(undefined).find((s) => s.id === value?.split(".")[0]);
  if (!section) return;
  const sub = menuFor(side)
    .concat(menuFor(undefined))
    .flatMap((s) => s.subs)
    .find((s) => s.id === value);
  if (value !== section.id && !sub) return;
  return { value: value!, section: section.id, label: (sub ?? section).label };
}

/** 예전 주소의 category가 메뉴에서 어느 대분류인지 */
export const sectionOfCategory: Record<string, string> = {
  outer: "outer",
  top: "top",
  bottom: "pants",
  dress: "dress",
  shoes: "shoes",
  bag: "bag",
  hat: "acc",
};
