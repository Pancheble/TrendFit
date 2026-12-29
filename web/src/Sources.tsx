// 실제 상품의 출처 안내. 이용 조건은 docs/architecture/reference/DATA_SOURCES.md에 있다
const link = { target: "_blank", rel: "noreferrer", className: "underline" };

export function Sources() {
  return (
    <main className="mx-auto flex max-w-[720px] flex-col gap-8 px-4 py-5 break-keep md:py-8">
      <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
        출처 안내
      </h1>
      <p>
        “실제 상품”은 공개 라이선스 데이터에서 가져왔어요. 옛 자료라 지금 파는
        상품인지는 알 수 없고, 가격이 없어서 여기서 살 수도 없어요.
      </p>
      <section className="flex flex-col gap-2">
        <h2 className="text-xl font-bold">신발, 가방, 모자</h2>
        <p>
          상품 정보와 사진은 Amazon.com이 제공한{" "}
          <a
            href="https://amazon-berkeley-objects.s3.amazonaws.com/index.html"
            {...link}
          >
            Amazon Berkeley Objects
          </a>
          이고,{" "}
          <a href="https://creativecommons.org/licenses/by/4.0/" {...link}>
            CC BY 4.0
          </a>
          으로 쓰고 있어요. Amazon이 TrendFit을 보증한다는 뜻은 아니에요.
        </p>
        <p>
          데이터셋을 만든 사람: Matthieu Guillaumin, Thomas Dideriksen, Kenan
          Deng, Himanshu Arora(Amazon.com), Jasmine Collins, Jitendra Malik(UC
          Berkeley)
        </p>
        <p>
          고친 것: 이름 끝의 사이즈를 빼고, 분류·색·소재를 우리 이름으로 바꾸고,
          사이즈만 다른 줄을 한 상품으로 묶고, 사진을 다시 압축했어요.
        </p>
      </section>
      <section className="flex flex-col gap-2">
        <h2 className="text-xl font-bold">화장품</h2>
        <p>
          상품 정보는{" "}
          <a href="https://world.openbeautyfacts.org/" {...link}>
            Open Beauty Facts
          </a>
          의 데이터이고,{" "}
          <a href="https://opendatacommons.org/licenses/odbl/1-0/" {...link}>
            Open Database License(ODbL) 1.0
          </a>
          으로 쓰고 있어요. 내용은{" "}
          <a href="https://opendatacommons.org/licenses/dbcl/1-0/" {...link}>
            DbCL
          </a>
          , 사진은 기여자들이 올린 것이고{" "}
          <a href="https://creativecommons.org/licenses/by-sa/3.0/" {...link}>
            CC BY-SA 3.0
          </a>
          이에요. 다시 압축한 사진도 같은 라이선스로 쓸 수 있어요. 포장 디자인의
          권리는 따로일 수 있어요.
        </p>
        <p>
          사용자들이 입력한 정보라 틀릴 수 있어요. 고친 것: 분류를 우리 이름으로
          바꾸고, 브랜드 표기를 맞추고, 같은 상품을 묶고, 속성을 자동으로
          붙였어요.
        </p>
        <p>
          <a
            href="/api/open-data/open-beauty-facts.jsonl"
            download
            className="font-bold underline"
          >
            고친 데이터 내려받기(JSONL, ODbL 1.0)
          </a>
        </p>
      </section>
    </main>
  );
}
