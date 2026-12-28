import type {
  Attributes,
  Home,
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

export const categoryLabels: Labels<Attributes["category"]> = {
  outer: "아우터",
  top: "상의",
  bottom: "하의",
  dress: "원피스",
  shoes: "신발",
  bag: "가방",
  hat: "모자",
  lip: "립",
  skincare: "스킨케어",
  haircare: "헤어케어",
};

// 메뉴와 목록 제목에서 쓰는 이름. 립은 메이크업 메뉴로 보인다
export const pageLabels: typeof categoryLabels = {
  ...categoryLabels,
  lip: "메이크업",
};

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

export const faceLabels: Labels<Exclude<Person, "photo">> = {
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

/** 홈의 "나를 위한 추천" 탭 */
export const homeTabLabels: Labels<Home["tabs"][number]["tab"]> = {
  clothes: "옷",
  makeup: "메이크업",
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
