import type {
  Attributes,
  ClothesFor,
  Conditions,
  CosmeticConditions,
  Person,
  Product,
  Reason,
  SkinType,
  Trend,
  Tryon,
} from "./api/client";

// 서버에 값이 늘어났는데 여기에 이름이 없으면 타입 검사가 실패한다
type Labels<T extends string | null | undefined> = Record<
  NonNullable<T>,
  string
>;

export const kindLabels: Labels<Product["kind"]> = {
  real: "실제 상품",
  virtual_seller: "가상 입점사 상품",
  synthetic: "합성 상품",
};

export const genderLabels: Labels<Product["gender"]> = {
  male: "남성",
  female: "여성",
  unisex: "공용",
  unknown: "확인하지 못했어요",
};

/** 추천과 목록에서 고르는 옷. 공용은 양쪽에 함께 나온다 */
export const sideLabels: Labels<ClothesFor> = {
  female: "여성",
  male: "남성",
};

export const categoryLabels: Labels<Attributes["category"]> = {
  outer: "아우터",
  top: "상의",
  bottom: "하의",
  dress: "원피스",
  shoes: "신발",
  bag: "가방",
  hat: "모자",
  lip: "립",
  skincare: "뷰티",
  haircare: "뷰티",
};

/** 메뉴, 목록, 검색에서 고르는 분류. 립은 말로 찾았을 때만 나온다 */
export const pageLabels: Labels<Conditions["categories"][number]> = {
  outer: "아우터",
  top: "상의",
  bottom: "하의",
  dress: "원피스",
  shoes: "신발",
  bag: "가방",
  hat: "모자",
  beauty: "뷰티",
  lip: "립",
};

/** 상품의 카테고리나 예전 주소의 값이 메뉴에서 어느 분류인지 */
export function shelfOf<T extends string>(category: T) {
  return ["skincare", "lip", "haircare"].includes(category)
    ? "beauty"
    : (category as Exclude<T, "skincare" | "lip" | "haircare">);
}

/** 성분으로 찾을 때 말로 고른 뷰티 제품. server/app/agent/cosmetics.py와 같다 */
export const cosmeticLabels: Labels<CosmeticConditions["category"]> = {
  skincare: "피부 제품",
  lip: "립 제품",
  haircare: "머리 제품",
};

type ColorKey = keyof typeof colorLabels;

/** 색으로 고르는 것이 뜻이 있는 종류에만, 그 종류에 흔한 색만 보인다 */
export function colorsOf(
  category?: Conditions["categories"][number],
): ColorKey[] {
  if (category === "beauty" || category === "lip")
    return ["red", "pink", "orange", "brown", "purple"];
  return Object.keys(colorLabels) as ColorKey[];
}

export const colorLabels: Labels<NonNullable<Attributes["color"]>["name"]> = {
  black: "검정",
  white: "흰색",
  gray: "회색",
  beige: "베이지",
  brown: "갈색",
  khaki: "카키",
  navy: "남색",
  blue: "파랑",
  green: "초록",
  yellow: "노랑",
  orange: "주황",
  red: "빨강",
  pink: "분홍",
  purple: "보라",
};

/** 카테고리보다 좁은 종류. 말로 찾을 때 쓴다 */
export const typeLabels: Labels<Conditions["kinds"][number]> = {
  jacket: "재킷",
  coat: "코트",
  puffer: "패딩",
  fleece: "후리스",
  tshirt: "티셔츠",
  shirt: "셔츠",
  knit: "니트",
  hoodie: "후드",
  pants: "바지",
  jeans: "청바지",
  slacks: "슬랙스",
  shorts: "반바지",
  skirt: "치마",
  mini_skirt: "짧은 치마",
  long_skirt: "긴 치마",
  sneakers: "운동화",
  loafers: "로퍼",
  boots: "부츠",
  tint: "틴트",
  lipstick: "립스틱",
};

export const fitLabels: Labels<Attributes["fit"]> = {
  slim: "슬림핏",
  regular: "레귤러핏",
  oversized: "오버핏",
};

export const patternLabels: Labels<Attributes["pattern"]> = {
  solid: "무지",
  stripe: "줄무늬",
  check: "체크",
  dot: "물방울",
  floral: "꽃무늬",
  graphic: "그래픽",
};

export const lengthLabels: Labels<Attributes["length"]> = {
  short: "짧은 기장",
  regular: "보통 기장",
  long: "긴 기장",
};

export const materialLabels: Labels<Attributes["materials"][number]> = {
  cotton: "면",
  linen: "리넨",
  wool: "울",
  denim: "데님",
  leather: "천연가죽",
  faux_leather: "인조가죽",
  polyester: "폴리에스터",
  nylon: "나일론",
  fleece: "기모",
};

export const moodLabels: Labels<Attributes["moods"][number]> = {
  minimal: "미니멀",
  casual: "캐주얼",
  street: "스트릿",
  formal: "단정한",
  romantic: "로맨틱",
  sporty: "스포티",
  vintage: "빈티지",
};

type Wearing = Tryon["slots"][number];

/** 입어 보기의 칸 */
export const slotLabels: Labels<Wearing["slot"]> = {
  outer: "아우터",
  top: "상의",
  bottom: "하의",
  dress: "원피스",
  shoes: "신발",
  bag: "가방",
  hair: "헤어",
  lip: "립",
};

export const hairLabels: Labels<Wearing["hair"]> = {
  long_straight: "긴 생머리",
  long_wave: "물결 웨이브",
  medium: "중단발",
  bob: "단발",
};

export const womanLabels: Labels<Extract<Person, `woman_${string}`>> = {
  woman_minimal: "미니멀",
  woman_casual: "캐주얼",
  woman_street: "스트릿",
  woman_formal: "단정한",
  woman_romantic: "로맨틱",
};

export const manLabels: Labels<Extract<Person, `man_${string}`>> = {
  man_minimal: "미니멀",
  man_casual: "캐주얼",
  man_street: "스트릿",
  man_formal: "단정한",
  man_vintage: "빈티지",
};

export const faceLabels: Labels<
  Extract<Person, "face_round" | "face_long" | "face_square">
> = {
  face_round: "둥근 얼굴",
  face_long: "긴 얼굴",
  face_square: "각진 얼굴",
};

// none은 화면에 오지 않는다. 서버가 빼고 준다
export const trendLabels: Labels<Trend["type"]> = {
  steady: "꾸준히 유행",
  flash: "반짝 유행",
  season: "시즌",
  none: "유행 아님",
};

/** 취향을 배우는 속성 */
export const attributeLabels: Labels<Reason["attributes"][number]> = {
  color: "색",
  fit: "핏",
  pattern: "패턴",
  length: "기장",
  material: "소재",
  mood: "분위기",
  style: "스타일",
};

export const skinTypeLabels: Labels<SkinType> = {
  dry: "건성",
  oily: "지성",
  combination: "복합성",
  sensitive: "민감성",
};
