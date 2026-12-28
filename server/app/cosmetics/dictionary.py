"""성분 이름 사전. 고친 뒤에는 저장해 둔 것을 `python -m app.cosmetics.store`로 다시 묶는다.

- `NAMES`: 한 줄이 성분 하나다. INCI 이름, 한글 이름, 전성분에 쓰이는 다른 표기와 옛 이름.
- `SAID`: 사람이 부르는 말. 조건을 찾을 때만 쓰고 전성분을 읽을 때는 쓰지 않는다.
- `GROUPS`: 다른 성분이지만 사람들이 한 이름으로 부르는 것.
- `GROUP_RULES`: 이름에 이 말이 들면 그 묶음에 넣는다. 사전에 새 이름을 더할 때 묶음에
  빠뜨리면, 파라벤을 뺐는데 Isobutylparaben이 든 상품이 나온다.

한글 이름을 아직 모르는 성분은 inci.py에 있다. 어디에도 없는 이름은 모르는 이름으로
남는다. 옛 이름 "Ceramide 2"처럼 둘로 갈라진 이름은 어느 쪽인지 알 수 없어 넣지 않는다.
식약처 원료성분정보를 받으면(#34) 그것으로 넓힌다.
"""

NAMES: tuple[tuple[str, ...], ...] = (
    # 바탕
    ("Water", "정제수", "Aqua", "Eau"),
    ("Glycerin", "글리세린", "Glycerol", "Glycerine"),
    ("Butylene Glycol", "부틸렌글라이콜", "부틸렌글리콜", "1,3-Butylene Glycol",
     "1,3-Butanediol"),
    ("Propylene Glycol", "프로필렌글라이콜", "프로필렌글리콜", "1,2-Propanediol"),
    ("Dipropylene Glycol", "다이프로필렌글라이콜", "디프로필렌글라이콜",
     "디프로필렌글리콜"),
    ("Propanediol", "프로판다이올", "프로판디올", "1,3-Propanediol"),
    ("Pentylene Glycol", "펜틸렌글라이콜", "펜틸렌글리콜", "1,2-Pentanediol"),
    ("1,2-Hexanediol", "1,2-헥산다이올", "1,2-헥산디올", "1,2-Dihydroxyhexane"),
    ("Alcohol", "에탄올", "Ethanol", "Ethyl Alcohol", "에틸알코올", "에칠알코올"),
    ("Alcohol Denat.", "변성알코올", "Denatured Alcohol"),
    ("Isopropyl Alcohol", "아이소프로필알코올", "이소프로필알코올", "Isopropanol"),
    # 보습과 유분
    ("Sodium Hyaluronate", "소듐하이알루로네이트", "소듐히알루로네이트"),
    ("Hyaluronic Acid", "하이알루로닉애씨드", "히알루론산"),
    ("Hydrolyzed Hyaluronic Acid", "하이드롤라이즈드하이알루로닉애씨드"),
    ("Hydrolyzed Sodium Hyaluronate", "하이드롤라이즈드소듐하이알루로네이트"),
    ("Sodium Acetylated Hyaluronate", "소듐아세틸레이티드하이알루로네이트"),
    ("Ceramide NP", "세라마이드엔피", "Ceramide 3", "Ceramide III", "세라마이드3"),
    ("Ceramide AP", "세라마이드에이피", "Ceramide 6 II", "Ceramide 6", "세라마이드6",
     "세라마이드6II"),
    ("Ceramide AS", "세라마이드에이에스", "Ceramide 4", "Ceramide 5"),
    ("Ceramide NS", "세라마이드엔에스"),
    ("Ceramide NG", "세라마이드엔지"),
    ("Ceramide EOP", "세라마이드이오피", "Ceramide 1", "세라마이드1"),
    ("Panthenol", "판테놀", "DL-Panthenol"),
    ("Dexpanthenol", "덱스판테놀", "D-Panthenol"),
    ("Betaine", "베타인", "Trimethylglycine"),
    ("Ammonium Lactate", "암모늄락테이트"),
    ("Urea", "우레아", "Carbamide"),
    ("Trehalose", "트레할로오스", "트레할로스"),
    ("Sodium PCA", "소듐피씨에이"),
    ("Squalane", "스쿠알란", "Perhydrosqualene"),
    ("Butyrospermum Parkii (Shea) Butter", "시어버터", "Shea Butter", "쉐어버터",
     "Butyrospermum Parkii Butter"),
    ("Petrolatum", "페트롤라툼", "Vaseline"),
    ("Mineral Oil", "미네랄오일", "Paraffinum Liquidum", "Liquid Paraffin",
     "White Oil"),
    ("Caprylic/Capric Triglyceride", "카프릴릭/카프릭트라이글리세라이드",
     "카프릴릭/카프릭트리글리세라이드"),
    ("Cetearyl Alcohol", "세테아릴알코올", "Cetostearyl Alcohol"),
    ("Cetyl Alcohol", "세틸알코올"),
    ("Stearic Acid", "스테아릭애씨드"),
    ("Dimethicone", "다이메티콘", "디메치콘", "디메티콘"),
    ("Cyclopentasiloxane", "사이클로펜타실록세인", "사이클로펜타실록산"),
    ("Cera Alba", "세라알바", "Beeswax", "비즈왁스"),
    ("Lanolin", "라놀린"),
    ("Ricinus Communis (Castor) Seed Oil", "피마자씨오일", "피마자오일", "Castor Oil",
     "Ricinus Communis Seed Oil"),
    # 조건으로 자주 말하는 성분
    ("Niacinamide", "나이아신아마이드", "Nicotinamide", "Nicotinic Acid Amide"),
    ("Ascorbic Acid", "아스코빅애씨드", "L-Ascorbic Acid"),
    ("Ascorbyl Glucoside", "아스코빌글루코사이드"),
    ("Tocopherol", "토코페롤"),
    ("Tocopheryl Acetate", "토코페릴아세테이트"),
    ("Retinol", "레티놀"),
    ("Retinyl Palmitate", "레티닐팔미테이트"),
    ("Retinal", "레틴알", "레티날", "Retinaldehyde"),
    ("Salicylic Acid", "살리실릭애씨드", "2-Hydroxybenzoic Acid"),
    ("Glycolic Acid", "글라이콜릭애씨드", "Hydroxyacetic Acid"),
    ("Lactic Acid", "락틱애씨드", "2-Hydroxypropanoic Acid"),
    ("Mandelic Acid", "만델릭애씨드"),
    ("Adenosine", "아데노신"),
    ("Allantoin", "알란토인"),
    ("Centella Asiatica Extract", "병풀추출물"),
    ("Madecassoside", "마데카소사이드"),
    ("Asiaticoside", "아시아티코사이드"),
    ("Colloidal Oatmeal", "콜로이달오트밀"),
    ("Aloe Barbadensis Leaf Juice", "알로에베라잎즙"),
    ("Zinc Oxide", "징크옥사이드", "CI 77947"),
    ("Titanium Dioxide", "티타늄디옥사이드", "CI 77891"),
    # 아래 둘은 국내 화장품에 쓸 수 없는 원료다. 해외 제품을 읽고 빼려고 둔다
    ("Benzoyl Peroxide", "벤조일퍼옥사이드", "Dibenzoyl Peroxide"),
    ("Azelaic Acid", "아젤라익애씨드", "아젤라산", "Nonanedioic Acid"),
    # 씻어 내는 성분
    ("Sodium Laureth Sulfate", "소듐라우레스설페이트", "SLES",
     "Sodium Laureth Sulphate"),
    ("Sodium Lauryl Sulfate", "소듐라우릴설페이트", "SLS", "Sodium Lauryl Sulphate",
     "Sodium Dodecyl Sulfate"),
    ("Cocamidopropyl Betaine", "코카미도프로필베타인"),
    ("Sodium Cocoyl Isethionate", "소듐코코일이세티오네이트",
     "소듐코코일이세치오네이트"),
    ("Hydrolyzed Keratin", "하이드롤라이즈드케라틴"),
    ("Behentrimonium Chloride", "베헨트라이모늄클로라이드", "베헨트리모늄클로라이드"),
    # 보존과 조절
    ("Phenoxyethanol", "페녹시에탄올", "2-Phenoxyethanol"),
    ("Methylparaben", "메틸파라벤", "Methyl Paraben", "메칠파라벤"),
    ("Ethylparaben", "에틸파라벤", "Ethyl Paraben", "에칠파라벤"),
    ("Propylparaben", "프로필파라벤", "Propyl Paraben"),
    ("Butylparaben", "부틸파라벤", "Butyl Paraben"),
    ("Ethylhexylglycerin", "에틸헥실글리세린", "에칠헥실글리세린"),
    ("Sodium Benzoate", "소듐벤조에이트"),
    ("Potassium Sorbate", "포타슘솔베이트", "포타슘소르베이트"),
    ("Chlorphenesin", "클로페네신"),
    ("Citric Acid", "시트릭애씨드"),
    ("Sodium Hydroxide", "소듐하이드록사이드"),
    ("Disodium EDTA", "다이소듐이디티에이", "디소듐이디티에이"),
    ("Xanthan Gum", "잔탄검"),
    ("Carbomer", "카보머"),
    ("Tromethamine", "트로메타민"),
    ("Sodium Chloride", "소듐클로라이드"),
    # 향료와, 이름을 따로 적게 한 착향제 알레르기 유발 성분 25가지(식약처 고시)
    ("Parfum", "향료", "Fragrance", "Perfume"),
    ("Alpha-Isomethyl Ionone", "알파-아이소메틸아이오논"),
    ("Amyl Cinnamal", "아밀신남알"),
    ("Amylcinnamyl Alcohol", "아밀신나밀알코올"),
    ("Anise Alcohol", "아니스알코올"),
    ("Benzyl Alcohol", "벤질알코올"),
    ("Benzyl Benzoate", "벤질벤조에이트"),
    ("Benzyl Cinnamate", "벤질신나메이트"),
    ("Benzyl Salicylate", "벤질살리실레이트"),
    ("Butylphenyl Methylpropional", "부틸페닐메틸프로피오날"),
    ("Cinnamal", "신남알"),
    ("Cinnamyl Alcohol", "신나밀알코올"),
    ("Citral", "시트랄"),
    ("Citronellol", "시트로넬올", "시트로넬롤"),
    ("Coumarin", "쿠마린"),
    ("Eugenol", "유제놀"),
    ("Evernia Furfuracea Extract", "나무이끼추출물"),
    ("Evernia Prunastri Extract", "참나무이끼추출물"),
    ("Farnesol", "파네솔"),
    ("Geraniol", "제라니올"),
    ("Hexyl Cinnamal", "헥실신남알"),
    ("Hydroxycitronellal", "하이드록시시트로넬알"),
    ("Isoeugenol", "아이소유제놀"),
    ("Limonene", "리모넨", "d-Limonene", "d-리모넨"),
    ("Linalool", "리날룰", "Linalol"),
    ("Methyl 2-Octynoate", "메틸2-옥티노에이트"),
    # 색
    ("Iron Oxides", "산화철"),  # 셋 가운데 무엇인지 적지 않은 것
    ("CI 77489", "CI 77489"),
    ("CI 77491", "적색산화철", "Iron Oxide Red"),
    ("CI 77492", "황색산화철", "Iron Oxide Yellow"),
    ("CI 77499", "흑색산화철", "Iron Oxide Black"),
    # 유럽 표기는 염이 다른 색소를 가르지 않는다(적색201호와 202호). 번호로만 둔다
    ("CI 15850", "CI 15850"),
    ("CI 45410", "CI 45410"),
    ("CI 19140", "황색4호", "Yellow 5"),
    ("Mica", "마이카", "CI 77019"),
)  # fmt: skip

SAID: dict[str, tuple[str, ...]] = {
    "Water": ("물",),
    "Niacinamide": ("비타민B3", "Vitamin B3", "니아신아마이드", "나이아신아미드"),
    "Petrolatum": ("바셀린",),
    "Mineral Oil": ("유동파라핀",),
    "Urea": ("요소",),
    "Cera Alba": ("밀랍",),
    "Salicylic Acid": ("살리실산",),
    "Glycolic Acid": ("글리콜산", "글리콜릭애씨드"),
    "Lactic Acid": ("젖산",),
    "Ascorbic Acid": ("아스코르브산",),
    "Citric Acid": ("구연산",),
    "Aloe Barbadensis Leaf Juice": ("알로에", "Aloe Vera"),
    "Linalool": ("리날로올",),
    "Zinc Oxide": ("산화아연",),
    "Titanium Dioxide": ("이산화티타늄", "이산화티탄"),
}

# 열쇠 → (이름, 다른 말, 드는 성분)
GROUPS: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]] = {
    "hyaluronics": (
        "히알루론산",
        ("히아루론산", "Hyaluronic Acid"),
        (
            "Hyaluronic Acid",
            "Sodium Hyaluronate",
            "Hydrolyzed Hyaluronic Acid",
            "Hydrolyzed Sodium Hyaluronate",
            "Sodium Acetylated Hyaluronate",
        ),
    ),
    "ceramides": (
        "세라마이드",
        ("Ceramide",),
        (
            "Ceramide NP",
            "Ceramide AP",
            "Ceramide AS",
            "Ceramide NS",
            "Ceramide NG",
            "Ceramide EOP",
        ),
    ),
    # 트레티노인처럼 화장품에 쓸 수 없는 것은 넣지 않는다
    "retinoids": (
        "레티노이드",
        ("Retinoid", "비타민A", "Vitamin A"),
        ("Retinol", "Retinal", "Retinyl Palmitate"),
    ),
    "vitamin_c": (
        "비타민C",
        ("Vitamin C",),
        ("Ascorbic Acid", "Ascorbyl Glucoside"),
    ),
    "vitamin_e": ("비타민E", ("Vitamin E",), ("Tocopherol", "Tocopheryl Acetate")),
    "panthenols": (
        "판테놀",
        ("비타민B5", "프로비타민B5", "Panthenol"),
        ("Panthenol", "Dexpanthenol"),
    ),
    "aha": ("AHA", ("아하",), ("Glycolic Acid", "Lactic Acid", "Mandelic Acid")),
    "cica": (
        "시카",
        ("Cica", "병풀"),
        ("Centella Asiatica Extract", "Madecassoside", "Asiaticoside"),
    ),
    # "향료"라고만 적거나 알레르기 유발 성분을 따로 적으므로 함께 본다. 벤질알코올은
    # 보존제로도 쓰지만 무엇으로 썼는지 적지 않아 함께 뺀다
    "fragrances": (
        "향료",
        ("향", "Fragrance", "Parfum"),
        (
            "Parfum",
            "Alpha-Isomethyl Ionone",
            "Amyl Cinnamal",
            "Amylcinnamyl Alcohol",
            "Anise Alcohol",
            "Benzyl Alcohol",
            "Benzyl Benzoate",
            "Benzyl Cinnamate",
            "Benzyl Salicylate",
            "Butylphenyl Methylpropional",
            "Cinnamal",
            "Cinnamyl Alcohol",
            "Citral",
            "Citronellol",
            "Coumarin",
            "Eugenol",
            "Evernia Furfuracea Extract",
            "Evernia Prunastri Extract",
            "Farnesol",
            "Geraniol",
            "Hexyl Cinnamal",
            "Hydroxycitronellal",
            "Isoeugenol",
            "Limonene",
            "Linalool",
            "Methyl 2-Octynoate",
        ),
    ),
    # 세틸알코올 같은 지방 알코올과 페녹시에탄올은 다른 성분이라 넣지 않는다
    "alcohols": (
        "알코올",
        ("Alcohol",),
        ("Alcohol", "Alcohol Denat.", "Isopropyl Alcohol"),
    ),
    "parabens": (
        "파라벤",
        ("Paraben",),
        ("Methylparaben", "Ethylparaben", "Propylparaben", "Butylparaben"),
    ),
    "sulfates": (
        "설페이트",
        ("Sulfate",),
        ("Sodium Laureth Sulfate", "Sodium Lauryl Sulfate"),
    ),
    "silicones": ("실리콘", ("Silicone",), ("Dimethicone", "Cyclopentasiloxane")),
    "iron_oxides": (
        "산화철",
        ("Iron Oxides",),
        ("Iron Oxides", "CI 77491", "CI 77492", "CI 77499"),
    ),
}

# 열쇠 → 이름에 드는 말. GROUPS의 성분에 더한다. "향료"에는 inci.py의 FRAGRANT를 더한다
GROUP_RULES: dict[str, str] = {
    "hyaluronics": r"hyaluron",
    # 스핑고신에 지방산이 붙은 것이 세라마이드다. 이름에 세라마이드가 없어도 넣는다
    "ceramides": r"^ceramide |(caprooyl|hydroxypalmitoyl|salicyloyl) (phyto)?sphing",
    "retinoids": r"retin(ol|al|yl|oate|oyl)",
    "vitamin_c": r"ascorb",
    "vitamin_e": r"tocopher|tocotrien",
    "panthenols": r"panthen",
    # 산만 넣는다. 산도를 맞추는 데 흔히 쓰는 시트릭애씨드와, 염은 넣지 않는다
    "aha": r"^(glycolic|lactic|mandelic|malic|tartaric) acid$",
    "cica": r"centella|^asiatic|madecass",
    "alcohols": r"^(alcohol|(iso)?propyl alcohol|isoamyl alcohol|[nt]-butyl alcohol)",
    "parabens": r"paraben",
    # 황산과 붙은 계면활성제. 소듐설페이트 같은 염과, 메토설페이트로 끝나는 컨디셔닝 성분은
    # 다른 것이다
    "sulfates": r"(laur|coc[oa]|coceth|myreth|pareth|trideceth|cetearyl|oleth|stearyl|alkyl)"
    r".*(?<!metho)(?<!etho)sul(f|ph)ate$|^sulfated castor oil$",
    # 표면만 실리콘으로 다듬은 실리카는 넣지 않는다
    "silicones": r"methicone|siloxane|siloxy|silicone|silsesquioxane|dimethicon|dimethyl silane"
    r"|oxytrimethylsilane",
    "iron_oxides": r"^(iron oxides|ci 774(89|91|92|99))$",
}
