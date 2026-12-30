import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

// schema.d.ts는 서버의 OpenAPI에서 만든다. 손으로 고치지 않고 `npm run api:gen`을 돌린다
export const api = createClient<paths>({
  baseUrl: window.location.origin,
  // 부를 때마다 찾아야 시험에서 fetch를 바꿔 끼울 수 있다
  fetch: (request) => globalThis.fetch(request),
});

export type Me = components["schemas"]["Me"];
export type Product = components["schemas"]["ProductOut"];
export type Attributes = components["schemas"]["Attributes"];
export type ProductDetail = components["schemas"]["ProductDetail"];
/** 상품을 누른 화면과 그 목록에서의 순서(1부터). 링크의 state로 넘겨 조회 기록에 남긴다 */
export type Clicked = {
  from: components["schemas"]["ViewFrom"];
  position?: number;
};
export type ListQuery = NonNullable<
  paths["/api/products"]["get"]["parameters"]["query"]
>;
export type Conditions = Required<components["schemas"]["SearchConditions"]>;
export type SearchQuery = NonNullable<
  paths["/api/search"]["get"]["parameters"]["query"]
>;
export type Chat = components["schemas"]["ChatOut"];
export type Cart = components["schemas"]["Cart"];
export type CartLine = components["schemas"]["CartLine"];
export type Payment = components["schemas"]["PaymentOut"];
export type Order = components["schemas"]["OrderOut"];
export type Outfit = components["schemas"]["OutfitOut"];
export type ComposedOutfit = components["schemas"]["ComposedOut"];
export type OutfitTalk = components["schemas"]["TalkOut"];
export type LooserOption = components["schemas"]["Option"];
export type Tryon = components["schemas"]["TryonOut"];
export type StartTryon = components["schemas"]["Start"];
export type SwapIn = components["schemas"]["SwapIn"];
export type Choice = components["schemas"]["Choice"];
export type TryonSetup = components["schemas"]["Setup"];
export type Clothing = components["schemas"]["ClothingOut"];
export type LensReading = components["schemas"]["LensReading"];
export type Person = components["schemas"]["Person"];
export type Trend = components["schemas"]["TrendItem"];
export type PhotoTrend = components["schemas"]["PhotoTrendItem"];
export type TrendGraph = components["schemas"]["TrendGraph"];
export type Home = components["schemas"]["HomeOut"];
export type Storefront = components["schemas"]["Storefront"];
export type Reason = components["schemas"]["Reason"];
export type Memory = components["schemas"]["Memory"];
export type Remembered = components["schemas"]["Remembered"];
export type Recommendation = components["schemas"]["TurnOut"];
export type CosmeticConditions = components["schemas"]["Conditions"];
export type CosmeticChange = components["schemas"]["Change"];
export type SkinType = components["schemas"]["SkinType"];
export type ClothesFor = NonNullable<
  components["schemas"]["ClothesFor"]["clothes_for"]
>;
