// MVP 시연 흐름: 로그인 → 말로 찾기 → 입어 보기 → 찜·결제 → 배치 → 달라진 홈
import { randomUUID } from "node:crypto";
import {
  expect,
  test as base,
  type Locator,
  type Page,
} from "@playwright/test";
import { run } from "./stack";

/** 토스 결제창 자리의 가짜. 화면 코드는 그대로 두고 받는 스크립트만 바꾼다 */
const fakeToss = `
  window.TossPayments = () => {
    let amount;
    return {
      widgets: () => ({
        setAmount: async (to) => { amount = to.value; },
        renderPaymentMethods: async () => {},
        renderAgreement: async () => {},
        requestPayment: async ({ orderId, successUrl }) => {
          const query = new URLSearchParams({ orderId, amount, paymentKey: "e2e-" + orderId });
          location.assign(successUrl + "?" + query);
        },
      }),
    };
  };
  window.TossPayments.ANONYMOUS = "anonymous";
`;

// 시험 중에는 바깥과 말하지 않는다
const test = base.extend<{ noOutside: void }>({
  noOutside: [
    async ({ context }, use) => {
      const outside: string[] = [];
      await context.route(/^https?:\/\/(?!localhost[:/])/, (route) => {
        const url = route.request().url();
        if (url === "https://js.tosspayments.com/v2/standard")
          return route.fulfill({
            contentType: "text/javascript",
            body: fakeToss,
          });
        outside.push(url);
        return route.abort();
      });
      await use();
      expect(outside).toEqual([]);
    },
    { auto: true },
  ],
});

async function logIn(page: Page, email: string, password: string) {
  await page.goto("/");
  await page.getByRole("link", { name: "로그인" }).click();
  await page.getByLabel("이메일").fill(email);
  await page.getByLabel("비밀번호").fill(password);
  await page.getByRole("button", { name: "로그인하기" }).click();
  await expect(page.getByRole("button", { name: "로그아웃" })).toBeVisible();
}

const section = (page: Page, heading: string) =>
  page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: heading }) });

/** 상품 카드의 찜 버튼 이름에서 상품 이름을 읽는다 */
async function names(where: Locator) {
  const hearts = where.getByRole("button", { name: /(찜하기|찜 해제)$/ });
  await expect(hearts.first()).toBeVisible();
  return (
    await hearts.evaluateAll((all) =>
      all.map((one) => one.getAttribute("aria-label")!),
    )
  ).map((label) => label.replace(/ (찜하기|찜 해제)$/, ""));
}

async function home(page: Page) {
  await page.goto("/");
  const mine = section(page, "나를 위한 추천");
  const popular = await names(section(page, "지금 인기 있는 상품"));
  const clothes = await names(mine);
  const clothesText = await mine.innerText();
  await mine.getByRole("button", { name: "메이크업", exact: true }).click();
  const makeup = await names(mine);
  const makeupText = await mine.innerText();
  return { popular, clothes, clothesText, makeup, makeupText };
}

/** 저장, 찜처럼 누르면 이름이 바뀌는 버튼. 목록을 받기 전에 누른 것은 무시된다 */
async function toggle(page: Page, from: string, to: string) {
  const before = page.getByRole("button", { name: from, exact: true });
  const after = page.getByRole("button", { name: to, exact: true });
  await expect(async () => {
    if (await before.isVisible()) await before.click();
    await expect(after).toBeVisible({ timeout: 2_000 });
  }).toPass();
}

test("시연 계정 A와 B는 인기 상품은 같고 추천이 다르다", async ({
  browser,
  baseURL,
}) => {
  const found = [];
  for (const who of ["A", "B"]) {
    const context = await browser.newContext({ baseURL });
    const page = await context.newPage();
    await logIn(
      page,
      `demo-${who.toLowerCase()}@trendfit.example`,
      process.env[`DEMO_${who}_PASSWORD`]!,
    );
    found.push(await home(page));

    // 시연 계정은 치수 입력과 얼굴 선택을 거치지 않고 바로 코디를 입는다
    await page.goto("/outfits");
    await page
      .getByRole("link", { name: /^가죽 재킷 코디/ })
      .first()
      .click();
    await page.getByRole("button", { name: "입어 보기" }).click();
    const worn = section(page, "지금 칸에 든 것");
    for (const name of [
      "레더 블랙 블루종",
      "울 화이트 니트",
      "데님 블랙 미니 스커트",
      "14호 핑크 글로우 틴트",
    ]) {
      await expect(worn.getByRole("link", { name })).toBeVisible();
    }
    await context.close();
  }
  const [a, b] = found;

  expect(a!.popular).toHaveLength(7);
  expect(b!.popular).toEqual(a!.popular);
  expect(b!.clothes).not.toEqual(a!.clothes);
  expect(b!.makeup).not.toEqual(a!.makeup);
  expect(a!.clothesText).toContain("저장한 레더 블랙 블루종에 맞춰 골랐어요");
  expect(b!.clothesText).not.toContain("맞춰 골랐어요");
});

test("찾고 입어 보고 찜하고 결제하면 배치 뒤에 홈이 달라진다", async ({
  page,
  request,
}) => {
  const email = `e2e-${randomUUID()}@example.com`;
  const password = randomUUID();
  const joined = await request.post("/api/signup", {
    data: { email, password },
  });
  expect(joined.status()).toBe(201);

  await logIn(page, email, password);
  const before = await home(page);
  expect(before.makeupText).toContain("지금은 인기순으로 보여 드려요");

  // 말로 찾기
  const search = page.getByRole("searchbox", { name: "검색" });
  await search.fill("핑크 틴트");
  await search.press("Enter");
  const understood = page.getByRole("region", { name: "이해한 조건" });
  await expect(
    understood.getByRole("button", { name: "분홍 빼기" }),
  ).toBeVisible();
  await expect(
    understood.getByRole("button", { name: "틴트 빼기" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "품절 빼기" }).click();
  await expect(page).toHaveURL(/in_stock=true/);
  const results = page.getByRole("main");
  const [bought, wished] = await names(results);

  // 찜
  await toggle(page, `${wished} 찜하기`, `${wished} 찜 해제`);

  // 결제
  await results
    .getByRole("listitem")
    .filter({
      has: page.getByRole("button", {
        name: `${bought} 찜하기`,
        exact: true,
      }),
    })
    .getByRole("link")
    .click();
  await expect(page.getByRole("heading", { name: bought })).toBeVisible();
  await page.getByRole("button", { name: "구매하기" }).click();
  await page.getByRole("link", { name: "1개 주문하기" }).click();
  await page.getByRole("button", { name: "다음" }).click();
  await page.getByLabel("주문 내용을 확인했고 결제에 동의해요").check();
  await page.getByRole("button", { name: /원 결제하기$/ }).click();
  await expect(page.getByText("테스트 결제가 끝났어요")).toBeVisible();

  // 코디를 저장하고 입어 보기에서 하의를 바꾼다
  await page.goto("/outfits");
  await page
    .getByRole("link", { name: /^가죽 재킷 코디/ })
    .first()
    .click();
  await toggle(page, "가죽 재킷 코디 저장", "가죽 재킷 코디 저장 취소");
  await page.getByRole("button", { name: "입어 보기" }).click();
  await page.getByLabel("키 (cm)").fill("170");
  await page.getByLabel("몸무게 (kg)").fill("60");
  await page.getByLabel("신발 사이즈 (mm)").fill("250");
  await page.getByLabel("동의해요").check();
  await page.getByRole("button", { name: "저장하고 시작하기" }).click();
  await page.getByRole("button", { name: "가상 얼굴" }).click();
  await page.getByRole("button", { name: "둥근 얼굴" }).click();
  await page
    .getByRole("region", { name: "바꿀 칸" })
    .getByRole("listitem")
    .getByRole("button", { disabled: false })
    .first()
    .click();
  // 워커가 만든 그림이 온 뒤에 고를 수 있다
  await expect(
    page.getByRole("img", { name: "하의 바꾼 모습 (예시)" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "이걸로 이어서 바꾸기" }).click();
  await expect(page.getByText("남겼어요.")).toBeVisible();

  // 방금 한 행동은 배치 전에는 홈에 보이지 않는다(ADR-0003)
  expect((await home(page)).makeupText).toContain(
    "지금은 인기순으로 보여 드려요",
  );
  run("app.reco.ranking");
  run("app.reco.home");
  const after = await home(page);

  expect(after.clothesText).toContain("찜하고, 사고, 고른 걸 보고 골랐어요");
  expect(before.clothesText).not.toContain("맞춰 골랐어요");
  expect(after.clothesText).toContain(
    "저장한 레더 블랙 블루종에 맞춰 골랐어요",
  );
  expect(after.clothes).not.toEqual(before.clothes);
  // 산 것과 찜한 것은 빠지고, 남은 추천의 이유가 그 행동이다
  expect(after.makeup).not.toEqual(before.makeup);
  expect(after.makeup).not.toContain(bought);
  expect(after.makeup).not.toContain(wished);
  expect(after.makeupText).toMatch(/(샀|찜했)어요/);
});
