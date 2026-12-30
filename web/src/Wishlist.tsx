import { useState } from "react";
import { Link } from "react-router";
import type { Product } from "./api/client";
import { pageLabels, shelfOf } from "./labels";
import { SavedOutfits } from "./Outfits";
import { ProductCard } from "./ProductList";
import { useWishlist } from "./wish";

type Category = keyof typeof pageLabels;

export function Wishlist() {
  const { me, list } = useWishlist();
  const [picked, setPicked] = useState<Category | null>(null);
  const items = list.data ?? [];
  const categories = (Object.keys(pageLabels) as Category[]).filter((c) =>
    items.some((p) => shelfOf(p.attributes.category) === c),
  );
  const category = picked && categories.includes(picked) ? picked : null;
  const inFolder = (folder: Category | null) =>
    items.filter((p) => !folder || shelfOf(p.attributes.category) === folder);

  return (
    <main className="mx-auto flex max-w-[1080px] flex-col gap-6 px-4 py-5 md:gap-8 md:py-8">
      <h1 className="text-2xl font-extrabold tracking-tight md:text-[32px]">
        찜
      </h1>
      {me.data === null && (
        <p>로그인하면 찜할 수 있어요. 위의 로그인을 눌러 주세요.</p>
      )}
      {list.isLoading && <p role="status">불러오는 중이에요</p>}
      {list.isError && <p role="alert">찜한 상품을 불러오지 못했어요.</p>}
      {list.data?.length === 0 && (
        <div className="flex flex-col items-center gap-4 py-20 text-center">
          <p className="text-lg font-bold">찜한 상품이 없어요</p>
          <Link
            to="/products"
            className="flex h-13 items-center rounded-lg bg-neutral-900 px-5 font-bold text-white"
          >
            상품 보러 가기
          </Link>
        </div>
      )}
      {items.length > 0 && (
        <>
          <div className="-mr-4 flex gap-3 overflow-x-auto pr-4 [scrollbar-width:none] md:mr-0 md:grid md:grid-cols-6 md:pr-0">
            {[null, ...categories].map((folder) => (
              <Folder
                key={folder ?? "all"}
                name={folder ? pageLabels[folder] : "전체"}
                items={inFolder(folder)}
                pressed={category === folder}
                onClick={() => setPicked(folder)}
              />
            ))}
          </div>
          <section className="flex flex-col gap-4">
            <h2 className="text-xl font-bold md:text-2xl">
              찜한 {category ? pageLabels[category] : "상품"}
            </h2>
            <ul className="-mx-4 grid grid-cols-2 gap-x-0.5 gap-y-6 md:mx-0 md:grid-cols-6 md:gap-y-7">
              {inFolder(category).map((product, i) => (
                <ProductCard
                  key={product.id}
                  product={product}
                  clicked={{ from: "wishlist", position: i + 1 }}
                />
              ))}
            </ul>
          </section>
        </>
      )}
      <SavedOutfits />
    </main>
  );
}

function Folder({
  name,
  items,
  pressed,
  onClick,
}: {
  name: string;
  items: Product[];
  pressed: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      className="group flex w-32 flex-none flex-col gap-2.5 text-left md:w-auto"
      onClick={onClick}
    >
      <span className="grid w-full grid-cols-2 gap-1 rounded-[10px] border-2 border-neutral-200 p-1.5 group-aria-pressed:border-neutral-900">
        {[0, 1, 2, 3].map((i) => (
          <span
            key={i}
            className="block aspect-square overflow-hidden rounded-lg bg-[#e6e9ee]"
          >
            {items[i]?.image_url && (
              <img
                src={items[i].image_url}
                alt=""
                className="size-full object-cover"
              />
            )}
          </span>
        ))}
      </span>
      <strong>{name}</strong>
      <span className="text-sm text-neutral-600">{items.length}개</span>
    </button>
  );
}
