"""피부 타입마다 앞이나 뒤에 둘 성분. 순서에만 쓰고 상품을 빼지 않는다.

- 건성, 지성: 피부과 전문의 62명의 합의 연구(JAAD 2025, doi:10.1016/j.jaad.2025.04.021)에서
  건조와 유분 고민에 뽑힌 성분이다. 연구가 다룬 것은 피부 타입이 아니라 피부 고민이다.
  벤조일퍼옥사이드도 뽑혔지만 국내 화장품에 쓸 수 없는 원료라 뺐다. 레티노이드도 화장품에
  쓰는 것만 본다. 히알루론산의 염까지 함께 보는 것은 연구가 아니라 우리가 정한 것이다.
- 민감성: 전문의 10명의 합의(J Cosmet Dermatol 2023, doi:10.1111/jocd.15519)에서 피하라고
  한 성분이다. 권한 성분의 합의는 없어 앞에 두는 것은 없다. 함께 적힌 포름알데하이드는
  국내 화장품에 쓸 수 없는 원료라 뺐다.
- 복합성: 합의를 찾지 못해 순서를 바꾸지 않는다.

연구가 다룬 것은 피부라서 앞에 두는 것은 스킨케어에만 쓴다. 피하라고 한 것은 조심하는
쪽으로 립과 헤어케어에도 쓴다.

동의율은 효과가 나타날 확률이 아니라서 점수로 곱하지 않는다. 해당 성분이 하나라도 있으면
똑같이 앞이나 뒤에 두어, 성분이 많이 적힌 상품이 유리해지지 않게 한다.
"""

from typing import NamedTuple

from app.cosmetics.conditions import SkinType


class Rule(NamedTuple):
    first: tuple[str, ...] = ()  # names.py의 열쇠. 하나라도 든 스킨케어를 앞에 둔다
    last: tuple[str, ...] = ()  # 하나라도 든 화장품을 뒤에 둔다


RULES = {
    SkinType.DRY: Rule(
        first=("ceramides", "hyaluronics", "Petrolatum", "Ammonium Lactate", "Urea")
    ),
    SkinType.OILY: Rule(first=("retinoids", "Salicylic Acid")),
    SkinType.SENSITIVE: Rule(last=("fragrances", "Tocopherol")),
    SkinType.COMBINATION: Rule(),
}
