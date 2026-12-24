import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { fetchMe } from "./Account";
import { api, type Memory, type SkinType, type TryonSetup } from "./api/client";
import { evidenceText, tasteText } from "./evidence";
import { skinTypeLabels, slotLabels } from "./labels";
import { MyForm, useMeasurements } from "./ProductDetail";
import { Chip, Chips } from "./ProductList";
import { agree, BodyForm, Consent, consentOf } from "./TryOnPerson";

const textButton =
  "h-11 flex-none px-3.5 text-sm whitespace-nowrap disabled:text-neutral-400";
const note = "text-sm break-keep text-neutral-600";
const EMPTY = "아직 안 넣었어요";
const FIRST = 10; // 본 상품까지 모두 근거라서 길어진다. 나머지는 눌러서 본다

/** 추천에 쓰는 기억과 내 정보를 보고 고치거나 지운다 */
export function Profile() {
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const userId = me.data?.id;
  const memory = useQuery({
    queryKey: ["memory", userId],
    enabled: userId !== undefined,
    queryFn: async () => {
      const { data } = await api.GET("/api/me/memory");
      if (!data) throw new Error("기억하고 있는 것을 불러오지 못했어요");
      return data;
    },
  });

  return (
    <main className="mx-auto flex max-w-[720px] flex-col gap-10 px-4 py-5 md:py-8">
      <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
        스타일 프로필
      </h1>
      {me.data === null && (
        <p>로그인하면 볼 수 있어요. 위의 로그인을 눌러 주세요.</p>
      )}
      {memory.isLoading && <p role="status">불러오는 중이에요</p>}
      {memory.isError && (
        <p role="alert">기억하고 있는 것을 불러오지 못했어요.</p>
      )}
      {memory.data && <Remembered items={memory.data.remembered} />}
      {userId && (
        <section className="flex flex-col gap-3">
          <div className="flex flex-col gap-1">
            <h2 className="text-xl font-bold">내 정보</h2>
            <p className={note}>고치면 바로 저장돼요</p>
          </div>
          <div className="border-t border-neutral-200">
            <Body userId={userId} />
            {memory.data && <OwnedItems items={memory.data.owned} />}
          </div>
        </section>
      )}
    </main>
  );
}

/** 지우면 바로 사라지고, 되돌리면 마지막에 지운 것부터 원래 자리로 돌아온다 */
function useForget() {
  const client = useQueryClient();
  const [gone, setGone] = useState<string[]>([]);
  const mark = (source: string, on: boolean) =>
    setGone((now) => [
      ...now.filter((s) => s !== source),
      ...(on ? [source] : []),
    ]);
  const change = useMutation({
    // 지우자마자 되돌려도 뒤바뀌지 않게 하나씩 보낸다
    scope: { id: "memory" },
    mutationFn: async ({ source, back }: { source: string; back: boolean }) => {
      const init = { params: { path: { source } } };
      const { response } = back
        ? await api.PUT("/api/me/memory/{source}", init)
        : await api.DELETE("/api/me/memory/{source}", init);
      if (!response.ok) throw new Error();
    },
    onMutate: ({ source, back }) => mark(source, !back),
    onError: (_, { source, back }) => mark(source, back),
    // 그사이 다시 받은 목록에는 지운 것이 없다
    onSuccess: (_, { back }) =>
      back ? client.invalidateQueries({ queryKey: ["memory"] }) : undefined,
  });
  return {
    left: <T extends { source: string }>(items: T[]) =>
      items.filter((item) => !gone.includes(item.source)),
    forget: (source: string) => change.mutate({ source, back: false }),
    /** 지운 뒤에 목록 아래에 보인다 */
    status: (done: string) => (
      <>
        <div role="status">
          {gone.length > 0 && (
            <p className="flex items-center gap-1 text-sm">
              {done}
              <button
                type="button"
                className={`${textButton} font-bold underline`}
                onClick={() =>
                  change.mutate({ source: gone.at(-1)!, back: true })
                }
              >
                되돌리기
              </button>
            </p>
          )}
        </div>
        {change.isError && (
          <p role="alert" className="text-sm">
            {change.variables.back ? "되돌리지" : "지우지"} 못했어요. 다시 해
            주세요.
          </p>
        )}
      </>
    ),
  };
}

function Remembered({ items }: { items: Memory["remembered"] }) {
  const { left, forget, status } = useForget();
  const [all, setAll] = useState(false);
  const found = left(items);

  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 className="text-xl font-bold">기억하고 있는 것</h2>
        <p className={note}>
          찜하고, 사고, 고른 걸 보고 자동으로 기억했어요. 틀리면 지워 주세요
        </p>
      </div>
      {found.length === 0 ? (
        <p>기억하고 있는 게 없어요. 찜하거나 사면 여기에 쌓여요</p>
      ) : (
        <ul className="border-t border-neutral-200">
          {found.slice(0, all ? undefined : FIRST).map((item) => {
            const taste = tasteText(item);
            return (
              <li
                key={item.source}
                className="flex items-center justify-between gap-3 border-b border-neutral-200 py-3"
              >
                <div className="flex min-w-0 flex-col gap-0.5">
                  <span className="text-[13px] text-neutral-600">
                    {slotLabels[item.slot]}
                  </span>
                  <strong className="break-keep">{taste}</strong>
                  <span className={note}>{evidenceText(item)}</span>
                </div>
                <button
                  type="button"
                  aria-label={`${taste} 지우기`}
                  className={textButton}
                  onClick={() => forget(item.source)}
                >
                  지우기
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {!all && found.length > FIRST && (
        <button
          type="button"
          className="h-12 rounded-lg border border-neutral-300 text-[15px] font-bold"
          onClick={() => setAll(true)}
        >
          모두 보기 ({found.length}개)
        </button>
      )}
      {status("지웠어요. 다음 추천부터 안 써요")}
    </section>
  );
}

/** 접어 둔 한 줄. 지금 값은 열지 않아도 보인다 */
function Row({
  title,
  value,
  children,
}: {
  title: string;
  value: string;
  children: ReactNode;
}) {
  return (
    <details className="group border-b border-neutral-200">
      <summary className="flex min-h-15 cursor-pointer list-none items-center gap-3 [&::-webkit-details-marker]:hidden">
        <h3 className="flex-none text-[17px] font-bold">{title}</h3>
        <span className={`${note} min-w-0 flex-1 truncate text-right`}>
          {value}
        </span>
        <span
          aria-hidden="true"
          className="text-xl leading-none group-open:rotate-45"
        >
          +
        </span>
      </summary>
      <div className="flex flex-col gap-4 pt-1 pb-6">{children}</div>
    </details>
  );
}

function Body({ userId }: { userId: string }) {
  const { saved, setup, save } = useMeasurements(userId);
  const skin = useQuery({
    queryKey: ["skin-type", userId],
    queryFn: async () => {
      const { data } = await api.GET("/api/me/skin-type");
      if (!data) throw new Error("피부 타입을 불러오지 못했어요");
      return data.skin_type;
    },
  });
  if (saved.isError || setup.isError || skin.isError)
    return <p role="alert">치수와 피부 타입을 불러오지 못했어요.</p>;
  if (!saved.data || !setup.data || skin.data === undefined)
    return <p role="status">불러오는 중이에요</p>;

  const { body } = setup.data;
  const sizes = body && [
    `${body.height_cm}cm`,
    `${body.weight_kg}kg`,
    `${body.shoe_mm}mm`,
  ];
  const parts = Object.values(saved.data).filter((v) => v !== null).length;
  // 한쪽에서 동의하면 다른 쪽도 동의한 것으로 다시 그린다
  const agreed = String(consentOf(setup.data, "body").agreed);

  return (
    <>
      <Row
        title="치수"
        value={
          [...(sizes ?? []), parts > 0 && `부위 ${parts}곳`]
            .filter(Boolean)
            .join(" · ") || EMPTY
        }
      >
        <p className={note}>상품 실측과 견주고 입어 볼 때 써요</p>
        <BodyForm
          key={`body-${agreed}`}
          setup={setup.data}
          title="키, 몸무게, 신발 사이즈"
          submitLabel="저장하기"
        />
        <MyForm
          key={`parts-${agreed}-${JSON.stringify(saved.data)}`}
          body={saved.data}
          signedIn
          setup={setup.data}
          pending={save.isPending}
          submitLabel="저장하기"
          onSave={(values) => save.mutate(values)}
        />
        {save.isError && <p role="alert">내 치수를 저장하지 못했어요.</p>}
      </Row>
      <Row title="피부" value={skin.data ? skinTypeLabels[skin.data] : EMPTY}>
        <Skin
          key={agreed}
          userId={userId}
          picked={skin.data}
          setup={setup.data}
        />
      </Row>
    </>
  );
}

function Skin({
  userId,
  picked,
  setup,
}: {
  userId: string;
  picked: SkinType | null;
  setup: TryonSetup;
}) {
  const client = useQueryClient();
  const { agreed } = consentOf(setup, "body");
  const [ok, setOk] = useState(agreed);
  const save = useMutation({
    mutationFn: async (skin_type: SkinType | null) => {
      if (skin_type) await agree(setup, "body");
      const { response } = skin_type
        ? await api.PUT("/api/me/skin-type", { body: { skin_type } })
        : await api.DELETE("/api/me/skin-type");
      if (!response.ok) throw new Error();
      return skin_type;
    },
    onSuccess: (skin_type) =>
      client.setQueryData(["skin-type", userId], skin_type),
    // 동의했는지가 달라진다
    onSettled: () =>
      client.invalidateQueries({ queryKey: ["tryon-setup", userId] }),
  });

  return (
    <>
      <p className={note}>화장품 순서를 정할 때만 써요</p>
      {!agreed && (
        <Consent setup={setup} kind="body" checked={ok} onChange={setOk} />
      )}
      <fieldset
        disabled={!ok || save.isPending}
        className="disabled:opacity-50"
      >
        <Chips label="피부 타입">
          {(Object.keys(skinTypeLabels) as SkinType[]).map((type) => (
            <Chip
              key={type}
              pressed={picked === type}
              onClick={() => save.mutate(type)}
            >
              {skinTypeLabels[type]}
            </Chip>
          ))}
        </Chips>
      </fieldset>
      {picked && (
        <button
          type="button"
          className={`${textButton} self-start px-0 underline`}
          disabled={save.isPending}
          onClick={() => save.mutate(null)}
        >
          피부 타입 지우기
        </button>
      )}
      {save.isError && <p role="alert">피부 타입을 저장하지 못했어요.</p>}
    </>
  );
}

function OwnedItems({ items }: { items: Memory["owned"] }) {
  const { left, forget, status } = useForget();
  const found = left(items);

  return (
    <Row
      title="가진 상품"
      value={found.length > 0 ? `${found.length}개` : "없어요"}
    >
      <p className={note}>
        산 상품은 추천하지 않고, 비슷한 옷은 뒤로 보내요. 이제 없는 상품은 빼
        주세요
      </p>
      <ul className="flex flex-col gap-3">
        {found.map(({ source, product }) => (
          <li key={source} className="flex items-center gap-3">
            <Link
              to={`/products/${product.id}`}
              className="flex min-w-0 flex-1 items-center gap-3"
            >
              <span className="block size-16 flex-none overflow-hidden rounded-lg bg-[#e6e9ee]">
                {product.image_url && (
                  <img
                    src={product.image_url}
                    alt=""
                    loading="lazy"
                    className="size-full object-cover"
                  />
                )}
              </span>
              <span className="truncate text-sm">{product.name}</span>
            </Link>
            <button
              type="button"
              aria-label={`${product.name} 빼기`}
              className={textButton}
              onClick={() => forget(source)}
            >
              빼기
            </button>
          </li>
        ))}
      </ul>
      {status("뺐어요. 다음 추천부터 다시 나올 수 있어요")}
    </Row>
  );
}
