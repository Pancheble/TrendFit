import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { fetchMe } from "./Account";
import { api } from "./api/client";

/** 내 찜 목록. 로그인하지 않았으면 부르지 않는다 */
export function useWishlist() {
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const userId = me.data?.id;
  const list = useQuery({
    queryKey: ["wishlist", userId],
    enabled: userId !== undefined,
    queryFn: async () => {
      const { data } = await api.GET("/api/me/wishlist");
      if (!data) throw new Error("찜한 상품을 불러오지 못했어요");
      return data;
    },
  });
  return { me, list };
}

export function HeartButton({
  id,
  name,
  className = "",
}: {
  id: string;
  name: string;
  className?: string;
}) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const { me, list } = useWishlist();
  const on = !!list.data?.some((p) => p.id === id);
  const toggle = useMutation({
    mutationFn: async () => {
      const params = { path: { product_id: id } };
      const { response } = on
        ? await api.DELETE("/api/me/wishlist/{product_id}", { params })
        : await api.PUT("/api/me/wishlist/{product_id}", { params });
      if (!response.ok) throw new Error();
    },
    // 다시 받을 때까지 눌린 상태를 잘못 보고 또 누르지 않게 기다린다
    onSuccess: () => client.invalidateQueries({ queryKey: ["wishlist"] }),
  });

  return (
    <button
      type="button"
      aria-label={`${name} ${on ? "찜 해제" : "찜하기"}`}
      aria-pressed={on}
      className={`grid place-items-center ${className}`}
      disabled={toggle.isPending}
      onClick={() => {
        // 로그인하지 않았으면 로그인이 필요하다고 알려 주는 찜 화면으로 보낸다
        if (me.data === null) navigate("/wishlist");
        else if (list.data) toggle.mutate();
      }}
    >
      <Heart fill={on ? "#c81e5b" : "rgba(20,20,24,.28)"} />
      {toggle.isError && (
        <span role="alert" className="sr-only">
          찜을 바꾸지 못했어요
        </span>
      )}
    </button>
  );
}

export function Heart({
  fill = "none",
  stroke = "#ffffff",
}: {
  fill?: string;
  stroke?: string;
}) {
  return (
    <svg
      viewBox="0 0 24 24"
      width="24"
      height="24"
      fill={fill}
      stroke={stroke}
      strokeWidth="1.6"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M12 20.5S3.5 15.6 3.5 9.3A4.6 4.6 0 0 1 12 6.9a4.6 4.6 0 0 1 8.5 2.4c0 6.3-8.5 11.2-8.5 11.2Z" />
    </svg>
  );
}
