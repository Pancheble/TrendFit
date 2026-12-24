"""전성분에 자주 나오는 INCI 이름. 한글 이름이 아직 없어 화면에도 INCI 이름으로 보인다.

Open Beauty Facts(2026-12-24 덤프)의 전성분 27,302개에서 많이 나온 이름을 하나씩 보고
넣었다. 뜻이 갈리는 말(Vitamin E, Aloe Vera), 잘린 조각(Sodium, Extract), 주소는 뺐다.
한 줄이 성분 하나이고, `;` 뒤는 같은 성분의 다른 표기와 다른 나라 말이다. 한글 이름은
식약처 원료성분정보를 받으면(#34) 채운다.
"""

# 향을 내는 성분과 정유. "향료"를 빼면 함께 뺀다. 유럽이 2023년에 따로 적게 한 향료
# 알레르기 유발 성분(EU 2023/1545)을 바탕으로 하고, 쓰임을 알 수 없으면 넣는 쪽을 골랐다
FRAGRANT = """
2-Methyl 5-Cyclohexylpentanol
Acetyl Cedrene
Alpha-Terpinene
Amyl Salicylate
Anethole
Anthemis Nobilis Flower Oil
Aroma; Flavor; Flavour; Natural Flavor
Benzaldehyde
Beta-Caryophyllene
Camphor
Cananga Odorata Flower Oil
Cananga Odorata Oil/Extract
Carvone
Cedrus Atlantica Bark Oil
Cinnamic Acid
Cinnamomum Zeylanicum Bark Oil
Citronellyl Methylcrotonate
Citrus Aurantifolia Oil
Citrus Aurantium Bergamia Fruit Oil
Citrus Aurantium Bergamia Peel Oil
Citrus Aurantium Dulcis Oil
Citrus Aurantium Dulcis Peel Oil
Citrus Aurantium Peel Oil
Citrus Grandis Peel Oil
Citrus Limon Peel Oil
Citrus Medica Limonum Peel Oil
Citrus Nobilis Peel Oil
Citrus Paradisi Peel Oil
Citrus Reticulata Peel Oil
Cymbopogon Citratus Leaf Oil
Cymbopogon Martini Oil
Dimethyl Phenethyl Acetate
Ethyl Vanillin
Ethylene Brassylate
Eucalyptol
Eucalyptus Globulus Leaf Oil
Eucalyptus Globulus Oil
Eucalyptus Oil
Eugenia Caryophyllus Oil
Geranyl Acetate
Heliotropine
Hexadecanolactone
Hexamethylindanopyran
Hexanal
Hexyl Salicylate
Hydroxyisohexyl 3-Cyclohexene Carboxaldehyde
Isoeugenyl Acetate
Jasminum Officinale Flower Extract
Juniperus Virginiana Oil
Lavandula Angustifolia Flower Extract
Lavandula Angustifolia Oil
Lavandula Hybrida Oil
Lavandula Oil/Extract
Linalyl Acetate
Litsea Cubeba Fruit Oil
Lonicera Caprifolium Flower Extract
Maltol
Melaleuca Alternifolia Leaf Oil; Tea Tree Oil
Mentha Arvensis Leaf Oil
Mentha Arvensis Leaf/Stem Oil
Mentha Piperita Leaf Water
Mentha Piperita Oil; Peppermint Oil
Mentha Viridis Leaf Oil
Menthol
Menthone Glycerin Acetal
Menthoxypropanediol
Menthyl Lactate
Methyl Benzoate
Methyl Salicylate
Pelargonium Graveolens Flower Oil
Pelargonium Graveolens Oil
Phenethyl Alcohol
Pinene
Pogostemon Cablin Leaf Oil
Pogostemon Cablin Oil
Rosa Canina Flower Extract
Rosa Centifolia Flower Extract
Rosa Damascena Flower Extract
Rosa Damascena Flower Oil
Rosa Damascena Flower Water
Rosa Gallica Flower Extract
Rose Ketones
Rosmarinus Officinalis Leaf Oil
Salvia Officinalis Oil
Salvia Sclarea Oil
Terpineol
Terpinolene
Tetramethyl Acetyloctahydronaphthalenes
Thymol
Trimethylbenzenepropanol
Trimethylcyclopentenyl Methylisopentenol
Vanilla Planifolia Fruit Extract
Vanillin
"""

OTHERS = """
1-Methylhydantoin-2-Imide
1-Naphthol
2,4-Diaminophenoxyethanol HCl
2,6-Dicarboxypyridine
2-Amino-3-Hydroxypyridine
2-Amino-4-Hydroxyethylaminoanisole Sulfate
2-Bromo-2-Nitropropane-1,3-Diol
2-Methyl-5-Hydroxyethylaminophenol
2-Methylresorcinol
2-Oleamido-1,3-Octadecanediol
3-O-Ethyl Ascorbic Acid
4-Amino-2-Hydroxytoluene
Acacia Senegal Gum
Acer Saccharum Extract
Acetic Acid
Acetone
Acetyl Dipeptide-1 Cetyl Ester
Acetyl Hexapeptide-8
Acetyl Tributyl Citrate
Acetylated Glycol Stearate
Acetylated Lanolin
Acetylated Lanolin Alcohol
Achillea Millefolium Extract
Acrylamide/Sodium Acryloyldimethyltaurate Copolymer
Acrylamidopropyltrimonium Chloride/Acrylamide Copolymer
Acrylates Copolymer
Acrylates Crosspolymer-4
Acrylates/Beheneth-25 Methacrylate Copolymer
Acrylates/C10-30 Alkyl Acrylate Crosspolymer
Acrylates/C12-22 Alkyl Methacrylate Copolymer
Acrylates/Dimethicone Copolymer
Acrylates/Octylacrylamide Copolymer
Acrylates/Polytrimethylsiloxymethacrylate Copolymer
Acrylates/Steareth-20 Methacrylate Copolymer
Acrylonitrile/Methyl Methacrylate/Vinylidene Chloride Copolymer
Adansonia Digitata Seed Oil
Adipic Acid/Neopentyl Glycol/Trimellitic Anhydride Copolymer
Aesculus Hippocastanum Seed Extract
Agar
Alanine
Algin
Aloe Barbadensis Extract
Aloe Barbadensis Gel
Aloe Barbadensis Leaf Extract
Aloe Barbadensis Leaf Juice Powder
Aloe Barbadensis Leaf Powder
Alpha-Arbutin
Alpha-Glucan Oligosaccharide
Althaea Officinalis Root Extract
Alumina
Aluminum Chlorohydrate; Aluminium Chlorohydrate
Aluminum Hydroxide; Aluminium Hydroxide; CI 77002
Aluminum Sesquichlorohydrate
Aluminum Starch Octenylsuccinate; Aluminium Starch Octenylsuccinate
Aluminum Stearates
Aluminum Zirconium Octachlorohydrex Gly
Aluminum Zirconium Tetrachlorohydrex Gly
Amaranthus Caudatus Seed Extract
Aminomethyl Propanediol
Aminomethyl Propanol
Ammonia
Ammonium Acryloyldimethyltaurate/VP Copolymer
Ammonium Chloride
Ammonium Glycyrrhizate
Ammonium Hydroxide
Ammonium Laureth Sulfate
Ammonium Lauryl Sulfate
Ammonium Polyacryloyldimethyl Taurate
Ammonium Sulfate
Amodimethicone
Amyloglucosidase
Anhydroxylitol
Anthemis Nobilis Flower Extract
Anthemis Nobilis Flower Water
Arachidic Acid
Arachidyl Alcohol
Arachidyl Glucoside
Arbutin
Arctium Lappa Root Extract
Argania Spinosa Kernel Oil; Argan Oil
Argania Spinosa Oil
Arginine; L-Arginine
Arginine HCl
Arnica Montana Flower Extract
Ascophyllum Nodosum Extract
Ascorbyl Palmitate
Ascorbyl Tetraisopalmitate
Asiatic Acid
Aspartic Acid
Astrocaryum Murumuru Seed Butter
Avena Sativa Kernel Extract
Avena Sativa Kernel Flour
Avena Sativa Kernel Oil
Avena Sativa Meal Extract
Avena Sativa Straw Extract
Avene Thermal Spring Water; Avene Aqua; Avene Thermal Spring Water (Avene Aqua)
Bakuchiol
Bambusa Arundinacea Stem Extract
Bambusa Arundinacea Stem Powder
Bambusa Vulgaris Extract
Bambusa Vulgaris Shoot Extract
Behenamidopropyl Dimethylamine
Behenic Acid
Behentrimonium Methosulfate
Behenyl Alcohol
Bentonite
Benzalkonium Chloride
Benzisothiazolinone
Benzoic Acid
Benzophenone-1
Benzophenone-3; Oxybenzone
Benzophenone-4
Benzotriazolyl Dodecyl p-Cresol
Benzylparaben
Beta-Carotene
Beta-Glucan
Beta-Sitosterol
Betula Alba Leaf Extract
BHA
BHT; Butylated Hydroxytoluene
Bifida Ferment Lysate
Biosaccharide Gum-1
Biosaccharide Gum-4
Biotin
Biotinoyl Tripeptide-1
Bis-Aminopropyl Dimethicone
Bis-Behenyl/Isostearyl/Phytosteryl Dimer Dilinoleyl Dimer Dilinoleate
Bis-Cetearyl Amodimethicone
Bis-Diglyceryl Polyacyladipate-2
Bis-Ethylhexyloxyphenol Methoxyphenyl Triazine
Bis-Hydroxy/Methoxy Amodimethicone
Bis-PEG-18 Methyl Ether Dimethyl Silane
Bis-PEG/PPG-14/14 Dimethicone
Bisabolol
Borago Officinalis Seed Oil
Boron Nitride
Brassica Campestris Seed Oil
Brassica Campestris Sterols
Bromelain
Butane
Buteth-3
Butyl Acetate
Butyl Methoxydibenzoylmethane; Avobenzone
Butylene Glycol Dicaprylate/Dicaprate
Butylene/Ethylene/Styrene Copolymer
Butyloctanol
Butyloctyl Salicylate
Butyrospermum Parkii Butter Extract
Butyrospermum Parkii Oil
C10-18 Triglycerides
C11-15 Pareth-7
C11-15 Pareth-9
C12-13 Alkyl Lactate
C12-13 Pareth-23
C12-13 Pareth-3
C12-14 Pareth-12
C12-15 Alkyl Benzoate
C12-15 Alkyl Lactate
C12-15 Pareth-3
C12-16 Alcohols
C12-20 Alkyl Glucoside
C12-22 Alkyl Acrylate/Hydroxyethylacrylate Copolymer
C13-14 Isoparaffin
C13-15 Alkane
C14-22 Alcohols
C15-19 Alkane
C18-36 Acid Triglyceride
C18-38 Alkyl Hydroxystearoyl Stearate
C20-22 Alcohols
C20-22 Alkyl Phosphate
C20-40 Alkyl Stearate
C30-45 Alkyldimethylsilyl Polypropylsilsesquioxane
Caesalpinia Spinosa Gum
Caffeine
Calcium Aluminum Borosilicate
Calcium Carbonate; CI 77220
Calcium Chloride
Calcium Gluconate
Calcium Glycerophosphate
Calcium Hydroxide
Calcium Lactate
Calcium Pantothenate
Calcium Pyrophosphate
Calcium Silicate
Calcium Sodium Borosilicate
Calendula Officinalis Extract
Calendula Officinalis Flower Extract
Calophyllum Inophyllum Seed Oil
Camelina Sativa Seed Oil
Camellia Japonica Flower Extract
Camellia Japonica Seed Oil
Camellia Oleifera Seed Oil
Camellia Sinensis Leaf Extract
Cannabis Sativa Seed Oil; Hemp Seed Oil; Organic Hemp Seed Oil
Canola Oil
Capric Acid
Caprylhydroxamic Acid
Caprylic Acid
Caprylic/Capric Glycerides
Capryloyl Glycerin/Sebacic Acid Copolymer
Capryloyl Glycine
Capryloyl Salicylic Acid
Caprylyl Glycol
Caprylyl Methicone
Caprylyl/Capryl Glucoside
Caramel
Carica Papaya Fruit Extract
Carnitine
Carnosine
Carrageenan; Chondrus Crispus (Carrageenan)
Carthamus Tinctorius Seed Oil
Cellulose
Cellulose Gum; Sodium Carboxymethyl Cellulose
Centaurea Cyanus Flower Extract
Centaurea Cyanus Flower Water
Centella Asiatica Leaf Extract
Cera Microcristallina; Microcrystalline Wax
Ceramide ADS
Ceramide AG
Ceramide EOH
Ceramide EOS
Ceratonia Siliqua Gum
Ceresin
Ceteareth-12
Ceteareth-20
Ceteareth-25
Ceteareth-30
Ceteareth-33
Ceteareth-6
Ceteareth-60 Myristyl Glycol
Cetearyl Behenate
Cetearyl Ethylhexanoate
Cetearyl Glucoside
Cetearyl Isononanoate
Cetearyl Olivate
Ceteth-10 Phosphate
Ceteth-20
Cetrimonium Bromide
Cetrimonium Chloride
Cetrimonium Methosulfate
Cetyl Acetate
Cetyl Dimethicone
Cetyl Esters
Cetyl Ethylhexanoate
Cetyl Hydroxyethylcellulose
Cetyl Palmitate
Cetyl PEG/PPG-10/1 Dimethicone
Cetyl Ricinoleate
Cetylpyridinium Chloride
Chamomilla Recutita Extract
Chamomilla Recutita Flower Extract
Charcoal Powder
Chenopodium Quinoa Seed Extract
Chlorella Vulgaris Extract
Chlorhexidine Digluconate
Chlorhexidine Dihydrochloride
Cholesterol
Chondrus Crispus Extract; Chondrus Crispus (Carrageenan) Extract
Chondrus Crispus Powder
Chrysanthellum Indicum Extract
Citrullus Lanatus Fruit Extract
Citrus Aurantifolia Fruit Extract
Citrus Aurantium Amara Flower Extract
Citrus Aurantium Dulcis Fruit Extract
Citrus Aurantium Dulcis Peel Extract
Citrus Grandis Fruit Extract
Citrus Grandis Seed Extract
Citrus Junos Fruit Extract
Citrus Limon Fruit Extract; Lemon Fruit Extract
Citrus Limon Peel Extract
Citrus Medica Limonum Peel Extract
Citrus Paradisi Fruit Extract
Climbazole
Cocamide DEA
Cocamide MEA
Cocamide Methyl MEA
Cocamide MIPA
Cocamidopropyl Hydroxysultaine
Cocamidopropyl PG-Dimonium Chloride Phosphate
Cocamidopropylamine Oxide
Coco-Betaine
Coco-Caprylate
Coco-Caprylate/Caprate
Coco-Glucoside
Cocodimonium Hydroxypropyl Hydrolyzed Keratin
Cocoglycerides
Coconut Acid
Coconut Alcohol
Coconut Alkanes
Cocos Nucifera Fruit Extract
Cocos Nucifera Fruit Juice
Cocos Nucifera Oil; Coconut Oil; Organic Coconut Oil; Organic Cocos Nucifera (Coconut) Oil
Cocos Nucifera Water
Coffea Arabica Seed Extract
Collagen
Collagen Amino Acids
Colostrum
Commiphora Myrrha Resin Extract
Copernicia Cerifera Cera; Carnauba Wax; Copernicia Cerifera (Carnauba) Wax; Copernicia Cerifera Wax
Copper Gluconate
Copper PCA
Copper Tripeptide-1
Corallina Officinalis Extract
Crambe Abyssinica Seed Oil
Creatine
Crocus Sativus Flower Extract
Cucumis Sativus Fruit Extract
Curcuma Longa Root Extract
Cyamopsis Tetragonoloba Gum
Cyanocobalamin
Cyclodextrin
Cyclohexasiloxane
Cyclomethicone
Cyclotetrasiloxane
Cystine
Daucus Carota Sativa Root Extract
Deceth-3
Decyl Glucoside
Decyl Oleate
Decylene Glycol
Dehydroacetic Acid
Dehydroxanthan Gum
Denatonium Benzoate
Dextrin
Diacetone Alcohol
Diatomaceous Earth
Diazolidinyl Urea
Dibutyl Adipate
Dicalcium Phosphate
Dicalcium Phosphate Dihydrate
Dicaprylyl Carbonate
Dicaprylyl Ether
Dicetyl Phosphate
Dicetyldimonium Chloride
Diethylamino Hydroxybenzoyl Hexyl Benzoate
Diethylhexyl Butamido Triazone
Diethylhexyl Carbonate
Diethylhexyl Sodium Sulfosuccinate
Diethylhexyl Syringylidenemalonate
Diglycerin
Diheptyl Succinate
Dihydroxyacetone
Diisopropyl Adipate
Diisopropyl Sebacate
Diisostearoyl Polyglyceryl-3 Dimer Dilinoleate
Diisostearyl Malate
Dilauryl Thiodipropionate
Dimethicone Crosspolymer
Dimethicone Propyl-PG Betaine
Dimethicone/PEG-10/15 Crosspolymer
Dimethicone/Polyglycerin-3 Crosspolymer
Dimethicone/Vinyl Dimethicone Crosspolymer
Dimethiconol
Dimethyl Ether
Dimethyl Isosorbide
Dimethyl Stearamine
Dimethyl Sulfone
Dimethylsilanol Hyaluronate
Dipalmitoyl Hydroxyproline
Dipalmitoylethyl Hydroxyethylmonium Methosulfate
Dipentaerythrityl Tetrahydroxystearate/Tetraisostearate
Dipeptide Diaminobutyroyl Benzylamide Diacetate
Dipotassium Glycyrrhizate
Dipotassium Phosphate
Dipropylene Glycol Dibenzoate
Disodium 2-Sulfolaurate
Disodium Cetearyl Sulfosuccinate
Disodium Cocoamphodiacetate
Disodium Cocoyl Glutamate
Disodium Distyrylbiphenyl Disulfonate
Disodium Laureth Sulfosuccinate
Disodium Lauryl Sulfosuccinate
Disodium Phosphate
Disodium Pyrophosphate
Disodium Stearoyl Glutamate
Distarch Phosphate
Disteardimonium Hectorite
Distearoylethyl Dimonium Chloride
Distearoylethyl Hydroxyethylmonium Methosulfate
Distearyldimonium Chloride
Divinyldimethicone/Dimethicone Copolymer
DMDM Hydantoin
Dodecane
Donkey Milk
Drometrizole Trisiloxane
Echinacea Purpurea Extract
Ecklonia Radiata Extract
Ectoin
EDTA
Elaeis Guineensis Kernel Oil
Elaeis Guineensis Oil
Epilobium Angustifolium Flower/Leaf/Stem Extract
Equisetum Arvense Extract
Equisetum Arvense Leaf Extract
Erythorbic Acid
Erythritol
Ethanolamine
Ethoxydiglycol
Ethyl Acetate
Ethyl Oleate
Ethyl Trimethylbenzoyl Phenylphosphinate
Ethylcellulose
Ethylene/Propylene Copolymer
Ethylene/Propylene/Styrene Copolymer
Ethylene/VA Copolymer
Ethylenediamine/Stearyl Dimer Dilinoleate Copolymer
Ethylhexyl Cocoate
Ethylhexyl Isononanoate
Ethylhexyl Methoxycinnamate; Octinoxate
Ethylhexyl Palmitate
Ethylhexyl Salicylate; Octyl Salicylate; Octisalate
Ethylhexyl Stearate
Ethylhexyl Triazone
Etidronic Acid
Etocrylene
Eucalyptus Globulus Leaf Extract
Euphorbia Cerifera Cera; Candelilla Wax; Candelilla Cera; Euphorbia Cerifera (Candelilla) Wax; Euphorbia Cerifera Wax
Euterpe Oleracea Fruit Extract
Ficus Carica Fruit Extract
Folic Acid
Formic Acid
Fructooligosaccharides
Fructose
Fucus Vesiculosus Extract
Fumaric Acid
Galactoarabinan
Gardenia Florida Fruit Extract
Gardenia Tahitensis Flower Extract
Gardenia Taitensis Flower
Gardenia Taitensis Flower Extract
Gelatin
Gelatin Crosspolymer
Gellan Gum
Ginkgo Biloba Leaf Extract
Glucomannan
Gluconolactone
Glucose; Dextrose
Glucose Oxidase
Glutamic Acid
Glutathione
Glycereth-2 Cocoate
Glycereth-26
Glyceryl Acrylate/Acrylic Acid Copolymer
Glyceryl Behenate
Glyceryl Caprylate
Glyceryl Caprylate/Caprate
Glyceryl Dibehenate
Glyceryl Dilaurate
Glyceryl Glucoside
Glyceryl Isostearate
Glyceryl Laurate
Glyceryl Linoleate
Glyceryl Linolenate
Glyceryl Oleate
Glyceryl Oleate Citrate
Glyceryl Polymethacrylate
Glyceryl Rosinate
Glyceryl Stearate; Glyceryl Monostearate
Glyceryl Stearate Citrate
Glyceryl Stearate SE
Glyceryl Undecylenate
Glycine
Glycine Soja Oil; Soybean Oil
Glycine Soja Seed Extract
Glycine Soja Sterols
Glycol Distearate; Ethylene Glycol Distearate
Glycol Stearate
Glycolipids
Glycyrrhetinic Acid
Glycyrrhiza Glabra Root Extract
Glycyrrhiza Inflata Root Extract
Goat Milk
Gossypium Herbaceum Flower Extract
Gossypium Herbaceum Seed Extract
Gossypium Herbaceum Seed Oil
Guar Hydroxypropyltrimonium Chloride
Haematococcus Pluvialis Extract
Hamamelis Virginiana Extract
Hamamelis Virginiana Leaf Extract
Hamamelis Virginiana Water
HDI/Trimethylol Hexyllactone Crosspolymer
Hectorite
Helianthus Annuus Hybrid Oil
Helianthus Annuus Seed Cera
Helianthus Annuus Seed Extract
Helianthus Annuus Seed Oil; Sunflower Seed Oil; Helianthus Annus Seed Oil
Helianthus Annuus Seed Wax
Hexadimethrine Chloride
Hexyl Laurate
Hexyldecanol
Hexyldecyl Laurate
Hexylene Glycol
Hibiscus Rosa-Sinensis Flower Extract
Hibiscus Sabdariffa Flower Extract
Hippophae Rhamnoides Fruit Extract
Hippophae Rhamnoides Oil
Histidine
Homosalate
Honey Extract
Houttuynia Cordata Extract
Humulus Lupulus Extract
Hydrated Silica
Hydrochloric Acid
Hydrofluorocarbon 152a
Hydrogen Dimethicone
Hydrogen Peroxide
Hydrogenated Castor Oil
Hydrogenated Castor Oil Dimer Dilinoleate
Hydrogenated Coco-Glycerides
Hydrogenated Coconut Oil
Hydrogenated Dimer Dilinoleyl/Dimethylcarbonate Copolymer
Hydrogenated Ethylhexyl Olivate
Hydrogenated Jojoba Oil
Hydrogenated Lecithin
Hydrogenated Microcrystalline Wax
Hydrogenated Olive Oil
Hydrogenated Olive Oil Unsaponifiables
Hydrogenated Palm Glycerides
Hydrogenated Palm Glycerides Citrate
Hydrogenated Palm Kernel Glycerides
Hydrogenated Palm Oil
Hydrogenated Polydecene
Hydrogenated Polyisobutene
Hydrogenated Rapeseed Oil
Hydrogenated Soybean Oil
Hydrogenated Starch Hydrolysate
Hydrogenated Styrene/Isoprene Copolymer
Hydrogenated Styrene/Methylstyrene/Indene Copolymer
Hydrogenated Vegetable Glycerides
Hydrogenated Vegetable Glycerides Citrate
Hydrogenated Vegetable Oil
Hydrolyzed Algin
Hydrolyzed Cicer Seed Extract
Hydrolyzed Collagen
Hydrolyzed Corn Protein
Hydrolyzed Corn Starch
Hydrolyzed Corn Starch Octenylsuccinate; Hydrolysed Corn Starch Octenylsuccinate
Hydrolyzed Elastin
Hydrolyzed Glycosaminoglycans
Hydrolyzed Jojoba Esters
Hydrolyzed Milk Protein
Hydrolyzed Oat Protein
Hydrolyzed Pea Protein
Hydrolyzed Pearl
Hydrolyzed Quinoa
Hydrolyzed Rice Protein
Hydrolyzed Silk
Hydrolyzed Soy Protein
Hydrolyzed Vegetable Protein
Hydrolyzed Vegetable Protein PG-Propyl Silanetriol
Hydrolyzed Wheat Protein
Hydrolyzed Wheat Starch
Hydroxyacetophenone
Hydroxyapatite
Hydroxyethyl Acrylate/Sodium Acryloyldimethyl Taurate Copolymer
Hydroxyethyl Urea
Hydroxyethylcellulose
Hydroxyethylpiperazine Ethane Sulfonic Acid
Hydroxypinacolone Retinoate
Hydroxypropyl Cyclodextrin
Hydroxypropyl Guar
Hydroxypropyl Guar Hydroxypropyltrimonium Chloride
Hydroxypropyl Methacrylate
Hydroxypropyl Methylcellulose
Hydroxypropyl Oxidized Starch PG-Trimonium Chloride
Hydroxypropyl Starch Phosphate
Hydroxypropyl Tetrahydropyrantriol
Hydroxypropylammonium Gluconate
Hydroxypropylcellulose
Hydroxypropylgluconamide
Hydroxypropyltrimonium Hyaluronate
Hydroxypropyltrimonium Hydrolyzed Wheat Protein
Hydroxypropyltrimonium Lemon Protein
Hydroxystearic Acid
Hylocereus Undatus Fruit Extract
Illite
Imidazolidinyl Urea
Inositol
Inulin
Inulin Lauryl Carbamate
Iodopropynyl Butylcarbamate; lodopropynyl Butylcarbamate
Isoamyl Laurate
Isoamyl p-Methoxycinnamate
Isobutane
Isobutylparaben
Isoceteth-20
Isodecyl Neopentanoate
Isododecane
Isohexadecane
Isoleucine
Isomalt
Isomerized Linoleic Acid
Isononyl Isononanoate
Isopentane
Isopentyldiol
Isopropyl Isostearate
Isopropyl Lauroyl Sarcosinate
Isopropyl Myristate
Isopropyl Palmitate
Isopropyl Titanium Triisostearate
Isopropylparaben
Isostearic Acid
Isostearyl Alcohol
Isostearyl Isostearate
Jojoba Esters
Juglans Regia Shell Powder
Kaolin; CI 77004; Kaolin Clay
Keratin
Keratin Amino Acids
Lactobacillus Ferment
Lactobacillus Ferment Lysate
Lactococcus Ferment Lysate
Lactoferrin
Lactoperoxidase
Lactose
Laminaria Digitata Extract
Laminaria Ochroleuca Extract
Lanolin Alcohol
Lanolin Oil
Lauramidopropyl Betaine
Lauramine Oxide
Laureth-10
Laureth-12
Laureth-2
Laureth-23
Laureth-3
Laureth-4
Laureth-5 Carboxylic Acid
Laureth-7
Laureth-7 Citrate
Laureth-9
Lauric Acid
Lauroyl Lysine
Lauroyl/Myristoyl Methyl Glucamide
Laurtrimonium Chloride
Lauryl Alcohol
Lauryl Betaine
Lauryl Glucoside
Lauryl Hydroxysultaine
Lauryl Lactate
Lauryl Lactyl Lactate
Lauryl Laurate
Lauryl PEG-9 Polydimethylsiloxyethyl Dimethicone
Lecithin
Lens Esculenta Seed Extract
Leucine
Leuconostoc/Radish Root Ferment Filtrate
Levulinic Acid
Limnanthes Alba Seed Oil
Linoleamidopropyl PG-Dimonium Chloride Phosphate
Linoleic Acid
Linolenic Acid
Linum Usitatissimum Seed Extract
Linum Usitatissimum Seed Oil
Lithium Magnesium Silicate
Lithothamnion Calcareum Extract
Lonicera Japonica Flower Extract
Lycium Barbarum Fruit Extract
Lysine
Lysine HCl; Lysine HCI
Lysozyme
m-Aminophenol
Macadamia Integrifolia Seed Oil
Macadamia Integrifolia/Tetraphylla Seed Oil
Macadamia Ternifolia Seed Oil
Macrocystis Pyrifera Extract
Madecassic Acid
Magnesium Aluminum Silicate
Magnesium Ascorbyl Phosphate
Magnesium Aspartate
Magnesium Carbonate; CI 77713
Magnesium Carbonate Hydroxide
Magnesium Chloride
Magnesium Citrate
Magnesium Gluconate
Magnesium Hydroxide
Magnesium Laureth Sulfate
Magnesium Lauryl Sulfate
Magnesium Myristate
Magnesium Nitrate
Magnesium Oxide
Magnesium Silicate
Magnesium Stearate
Magnesium Sulfate
Magnolia Officinalis Bark Extract
Malic Acid
Maltitol
Maltodextrin
Maltose
Malva Sylvestris Flower Extract
Mangifera Indica Fruit Extract
Mangifera Indica Seed Butter
Mannitol
Mannose
Maranta Arundinacea Root Powder
Maris Aqua; Sea Water
Maris Limus Extract
Maris Sal; Sea Salt
Mauritia Flexuosa Fruit Oil
Mel; Honey; Mel (Honey)
Mel Extract
Melia Azadirachta Flower Extract
Melia Azadirachta Leaf Extract
Melia Azadirachta Seed Oil
Melissa Officinalis Leaf Extract
Mentha Aquatica Leaf Extract
Mentha Piperita Leaf Extract
Methicone
Methyl Cocoate
Methyl Diisopropyl Propionamide
Methyl Gluceth-20
Methyl Glucose Sesquistearate
Methyl Methacrylate Crosspolymer
Methyl Trimethicone
Methylchloroisothiazolinone
Methylene Bis-Benzotriazolyl Tetramethylbutylphenol
Methylisothiazolinone
Methylpropanediol
Microcrystalline Cellulose
Milk Protein
MIPA-Laureth Sulfate
Monosodium Citrate
Montmorillonite
Moringa Oleifera Seed Extract
Moringa Oleifera Seed Oil
Myristic Acid
Myristyl Alcohol
Myristyl Glucoside
Myristyl Myristate
Myrtrimonium Bromide
N-Butyl Alcohol
Nelumbo Nucifera Flower Extract
Neopentyl Glycol Dicaprylate/Dicaprate
Neopentyl Glycol Diheptanoate
Niacin; Nicotinic Acid
Nigella Sativa Seed Oil
Nitrocellulose
Nitrogen
Nylon-12
o-Cymen-5-ol
Ocimum Sanctum Leaf Extract
Octadecyl Di-t-Butyl-4-Hydroxyhydrocinnamate
Octenidine HCl; Octenidine HCI
Octocrylene
Octylacrylamide/Acrylates/Butylaminoethyl Methacrylate Copolymer
Octyldodecanol
Octyldodecyl Myristate
Octyldodecyl Neopentanoate
Octyldodecyl Stearoyl Stearate
Oenothera Biennis Oil
Olaflur
Olea Europaea Fruit Extract
Olea Europaea Fruit Oil; Olive Oil; Olea Europaea Oil; Olive Fruit Oil; Organic Olive Oil
Olea Europaea Leaf Extract
Olea Europaea Oil Unsaponifiables
Oleanolic Acid
Oleic Acid
Oleic/Linoleic/Linolenic Polyglycerides
Oleth-10
Oleth-20
Oleth-30
Oleth-5
Oleyl Alcohol
Oleyl Erucate
Olive Oil PEG-7 Esters
Olus Oil
Opuntia Ficus-Indica Stem Extract
Orbignya Oleifera Seed Oil
Oryza Sativa Bran Cera
Oryza Sativa Bran Extract
Oryza Sativa Bran Oil
Oryza Sativa Bran Wax
Oryza Sativa Extract
Oryza Sativa Starch
Oryzanol
Ostrea Shell Extract
Ozokerite
p-Aminophenol
p-Anisic Acid
p-Hydroxyanisole
p-Phenylenediamine
Paeonia Officinalis Flower Extract
Paeonia Suffruticosa Root Extract
Palm Acid
Palm Kernel Acid
Palmitamidopropyltrimonium Chloride
Palmitic Acid
Palmitoyl Hexapeptide-12
Palmitoyl Pentapeptide-4
Palmitoyl Tetrapeptide-7
Palmitoyl Tripeptide-1
Palmitoyl Tripeptide-38
Palmitoyl Tripeptide-5
Panax Ginseng Root Extract
Panthenyl Ethyl Ether
Pantolactone
Papain
Paraffin
Passiflora Edulis Seed Oil
Passiflora Incarnata Fruit Extract
Paullinia Cupana Seed Extract
PCA
PCA Glyceryl Oleate
Pectin
PEG-10 Dimethicone
PEG-100
PEG-100 Stearate
PEG-115M
PEG-12
PEG-12 Dimethicone
PEG-120 Methyl Glucose Dioleate
PEG-120 Methyl Glucose Trioleate
PEG-14M
PEG-150
PEG-150 Distearate
PEG-150 Pentaerythrityl Tetrastearate
PEG-18 Glyceryl Oleate/Cocoate
PEG-20 Glyceryl Triisostearate
PEG-20 Methyl Glucose Sesquistearate
PEG-20 Stearate
PEG-200 Hydrogenated Glyceryl Palmate
PEG-2M
PEG-3 Distearate
PEG-30 Dipolyhydroxystearate
PEG-30 Glyceryl Stearate
PEG-32
PEG-35 Castor Oil
PEG-4
PEG-4 Dilaurate
PEG-4 Laurate
PEG-4 Rapeseedamide
PEG-40
PEG-40 Castor Oil
PEG-40 Hydrogenated Castor Oil
PEG-40 Sorbitan Perisostearate
PEG-40 Sorbitan Peroleate
PEG-40 Stearate
PEG-45M
PEG-55 Propylene Glycol Oleate
PEG-55 Stearate
PEG-6
PEG-6 Caprylic/Capric Glycerides
PEG-60 Almond Glycerides
PEG-60 Hydrogenated Castor Oil
PEG-7 Amodimethicone
PEG-7 Glyceryl Cocoate
PEG-7 Propylheptyl Ether
PEG-75 Lanolin
PEG-75 Stearate
PEG-7M
PEG-8
PEG-8 Dimethicone
PEG-8 Distearate
PEG-8 Laurate
PEG-8 Stearate
PEG-80 Sorbitan Laurate
PEG-9 Polydimethylsiloxyethyl Dimethicone
PEG-90 Glyceryl Isostearate
PEG-90M
PEG/PPG-120/10 Trimethylolpropane Trioleate
PEG/PPG-14/4 Dimethicone
PEG/PPG-17/6 Copolymer
PEG/PPG-18/18 Dimethicone
PEG/PPG/Polybutylene Glycol-8/5/3 Glycerin
Pentaerythrityl Distearate
Pentaerythrityl Tetra-di-t-butyl Hydroxyhydrocinnamate
Pentaerythrityl Tetraethylhexanoate
Pentaerythrityl Tetraisostearate
Pentasodium Pentetate
Pentasodium Triphosphate
Perlite
Persea Gratissima Fruit Extract
Persea Gratissima Oil; Avocado Oil
Phenyl Methyl Pyrazolone
Phenyl Trimethicone
Phenylalanine
Phenylbenzimidazole Sulfonic Acid
Phenylpropanol
Phosphatidylcholine
Phospholipids
Phosphoric Acid
Phthalic Anhydride/Trimellitic Anhydride/Glycols Copolymer
Phyllanthus Emblica Fruit Extract
Phytantriol
Phytic Acid
Phytosphingosine
Phytosterols
Phytosteryl/Isostearyl/Cetyl/Stearyl/Behenyl Dimer Dilinoleate
Phytosteryl/Octyldodecyl Lauroyl Glutamate
Piroctone Olamine
Plukenetia Volubilis Seed Oil
Plumeria Acutifolia Flower Extract
Poloxamer 124
Poloxamer 184
Poloxamer 338
Poloxamer 407
Poloxamine 1307
Poly C10-30 Alkyl Acrylate
Polyacrylamide
Polyacrylate Crosspolymer-6
Polyacrylate-13
Polyacrylic Acid
Polyaminopropyl Biguanide
Polybutene
Polybutylene Terephthalate
Polyester-23
Polyethylene
Polyethylene Glycol
Polyethylene Terephthalate
Polyglutamic Acid
Polyglycerin-10
Polyglycerin-3
Polyglyceryl-10 Caprylate/Caprate
Polyglyceryl-10 Laurate
Polyglyceryl-10 Myristate
Polyglyceryl-10 Stearate
Polyglyceryl-2 Caprate
Polyglyceryl-2 Diisostearate
Polyglyceryl-2 Dipolyhydroxystearate
Polyglyceryl-2 Stearate
Polyglyceryl-2 Triisostearate
Polyglyceryl-3 Beeswax
Polyglyceryl-3 Caprate
Polyglyceryl-3 Caprylate
Polyglyceryl-3 Dicitrate/Stearate
Polyglyceryl-3 Diisostearate
Polyglyceryl-3 Distearate
Polyglyceryl-3 Methylglucose Distearate
Polyglyceryl-3 Polyricinoleate
Polyglyceryl-3 Stearate
Polyglyceryl-4 Caprate
Polyglyceryl-4 Diisostearate/Polyhydroxystearate/Sebacate
Polyglyceryl-4 Isostearate
Polyglyceryl-4 Laurate
Polyglyceryl-4 Oleate
Polyglyceryl-6 Behenate
Polyglyceryl-6 Caprylate
Polyglyceryl-6 Distearate
Polyglyceryl-6 Laurate
Polyglyceryl-6 Stearate
Polygonum Cuspidatum Root Extract
Polyhydroxystearic Acid
Polyisobutene
Polymethyl Methacrylate
Polymethylsilsesquioxane
Polymnia Sonchifolia Root Juice
Polypropylene
Polypropylsilsesquioxane
Polyquaternium-10
Polyquaternium-11
Polyquaternium-16
Polyquaternium-22
Polyquaternium-37
Polyquaternium-39
Polyquaternium-4
Polyquaternium-47
Polyquaternium-51
Polyquaternium-53
Polyquaternium-55
Polyquaternium-6
Polyquaternium-67
Polyquaternium-7
Polyquaternium-73
Polysilicone-11
Polysilicone-15
Polysorbate 20
Polysorbate 60
Polysorbate 80
Polyurethane-1
Polyurethane-11
Polyurethane-2
Polyurethane-35
Polyvinyl Alcohol
Polyvinyl Butyral
Portulaca Oleracea Extract
Potassium Acesulfame
Potassium Alum
Potassium Carbonate
Potassium Cetyl Phosphate
Potassium Chloride
Potassium Citrate
Potassium Cocoate
Potassium Cocoyl Glycinate
Potassium Hyaluronate
Potassium Hydroxide
Potassium Lactate
Potassium Nitrate
Potassium Olivate
Potassium Phosphate
Potassium Stearate
Potassium Thiocyanate
Potassium Thioglycolate
PPG-1 Trideceth-6
PPG-1-PEG-9 Lauryl Glycol Ether
PPG-12
PPG-14 Butyl Ether
PPG-15 Stearyl Ether
PPG-2 Hydroxyethyl Cocamide
PPG-26-Buteth-26
PPG-3 Benzyl Ether Myristate
PPG-3 Myristyl Ether
PPG-5-Ceteth-20
PPG-6
PPG-9
Proline
Propane
Propolis Extract
Propyl Gallate
Propylene Carbonate
Propylene Glycol Dicaprylate/Dicaprate
Propylheptyl Caprylate
Prunus Amygdalus Dulcis Fruit Extract
Prunus Amygdalus Dulcis Oil; Sweet Almond Oil; Almond Oil
Prunus Amygdalus Dulcis Seed Extract
Prunus Armeniaca Kernel Oil; Apricot Kernel Oil
Prunus Armeniaca Seed Powder
Prunus Persica Fruit Extract
Prunus Persica Kernel Oil
Prunus Serrulata Flower Extract
Psidium Guajava Fruit Extract
Pullulan
Pumice
Punica Granatum Extract
Punica Granatum Fruit Extract
Punica Granatum Fruit Juice
Punica Granatum Seed Oil
PVM/MA Copolymer
PVP
Pyridoxine HCl; Pyridoxine HCI
Pyrus Malus Extract
Pyrus Malus Fruit Extract; Apple Fruit Extract
Quartz
Quaternium-18
Quaternium-80
Quaternium-87
Quaternium-91
Rayon
Rebaudioside A
Resorcinol
Retinyl Acetate
Retinyl Linoleate
Retinyl Propionate
Rhamnose
Rhus Verniciflua Peel Cera
Rosa Canina Fruit Extract
Rosa Canina Fruit Oil
Rosa Moschata Seed Oil
Rosmarinus Officinalis Extract
Rosmarinus Officinalis Leaf Extract; Rosemary Leaf Extract
Royal Jelly
Royal Jelly Extract
Rubus Idaeus Fruit Extract
Rubus Idaeus Seed Oil
Saccharide Isomerate
Saccharin
Saccharomyces Cerevisiae Extract
Saccharomyces Ferment
Saccharomyces Ferment Filtrate
Saccharomyces/Copper Ferment
Saccharomyces/Magnesium Ferment
Saccharomyces/Silicon Ferment
Saccharomyces/Zinc Ferment
Saccharum Officinarum Extract; Sugar Cane Extract
Salicornia Herbacea Extract
Salix Alba Bark Extract
Salvia Officinalis Leaf Extract
Sarcosine
Sclerocarya Birrea Seed Oil
Sclerotium Gum
Scutellaria Baicalensis Root Extract
Serenoa Serrulata Fruit Extract
Sericin
Serine
Sesamum Indicum Seed Oil
Shea Butter Ethyl Esters
Silica; Silicon Dioxide
Silica Dimethyl Silylate
Silica Silylate
Silicone Quaternium-26
Silk Amino Acids
Simethicone
Simmondsia Chinensis Seed Oil; Jojoba Seed Oil; Jojoba Oil
Sine Adipe Lac
Snail Secretion Filtrate
Sodium Acetate
Sodium Acrylate/Sodium Acryloyldimethyl Taurate Copolymer
Sodium Acrylates Copolymer
Sodium Acrylates/C10-30 Alkyl Acrylate Crosspolymer
Sodium Anisate
Sodium Ascorbyl Phosphate
Sodium Benzotriazolyl Butylphenol Sulfonate
Sodium Bicarbonate; Baking Soda; Sodium Bicarbonate (Baking Soda)
Sodium Butylparaben
Sodium C12-13 Pareth Sulfate
Sodium C14-16 Olefin Sulfonate
Sodium Caproyl/Lauroyl Lactylate
Sodium Carbomer
Sodium Carbonate
Sodium Carboxymethyl Betaglucan
Sodium Cetearyl Sulfate
Sodium Citrate
Sodium Coceth Sulfate
Sodium Coco-Sulfate
Sodium Cocoamphoacetate
Sodium Cocoate
Sodium Cocoyl Apple Amino Acids
Sodium Cocoyl Glutamate
Sodium Cocoyl Glycinate
Sodium Dehydroacetate
Sodium DNA
Sodium Dodecylbenzenesulfonate
Sodium Ethylparaben
Sodium Fluoride
Sodium Gluconate
Sodium Glutamate
Sodium Glycolate
Sodium Hexametaphosphate
Sodium Hyaluronate Crosspolymer
Sodium Hydrolyzed Potato Starch Dodecenylsuccinate
Sodium Hydroxymethylglycinate
Sodium Hydroxypropyl Starch Phosphate
Sodium Isethionate
Sodium Lactate
Sodium Laurate
Sodium Laureth-12 Sulfate
Sodium Lauroamphoacetate
Sodium Lauroyl Glutamate
Sodium Lauroyl Glycinate
Sodium Lauroyl Isethionate
Sodium Lauroyl Lactylate
Sodium Lauroyl Methyl Isethionate
Sodium Lauroyl Oat Amino Acids
Sodium Lauroyl Sarcosinate
Sodium Lauryl Glucose Carboxylate
Sodium Lauryl Sulfoacetate
Sodium Levulinate
Sodium Metabisulfite
Sodium Metasilicate
Sodium Methyl 2-Sulfolaurate
Sodium Methyl Cocoyl Taurate
Sodium Methyl Lauroyl Taurate
Sodium Methyl Oleoyl Taurate
Sodium Methylparaben
Sodium Methyltaurate
Sodium Monofluorophosphate
Sodium Myreth Sulfate
Sodium Myristoyl Sarcosinate
Sodium Nitrate
Sodium Oleate
Sodium Olivate
Sodium Palm Kernelate
Sodium Palmate
Sodium Palmitate
Sodium Phenylbenzimidazole Sulfonate
Sodium Phytate
Sodium Polyacrylate
Sodium Polyacryloyldimethyl Taurate
Sodium Polyglutamate
Sodium Polymethacrylate
Sodium Polynaphthalenesulfonate
Sodium Propylparaben
Sodium Rapeseedate
Sodium Saccharin
Sodium Salicylate
Sodium Shea Butterate
Sodium Silicate
Sodium Stannate
Sodium Starch Octenylsuccinate
Sodium Stearate
Sodium Stearoyl Glutamate
Sodium Stearoyl Lactylate
Sodium Styrene/Acrylates Copolymer
Sodium Sulfate
Sodium Sulfite
Sodium Tallowate
Sodium Thiosulfate
Sodium Trideceth Sulfate
Sodium Xylenesulfonate
Soluble Collagen
Sorbic Acid
Sorbitan Caprylate
Sorbitan Isostearate
Sorbitan Laurate
Sorbitan Oleate
Sorbitan Olivate
Sorbitan Palmitate
Sorbitan Sesquioleate
Sorbitan Stearate
Sorbitan Tristearate
Sorbitol
Soy Acid
Soy Amino Acids
Sphingomonas Ferment Extract
Spirulina Platensis Extract
Squalene
Stannous Chloride
Stannous Fluoride
Starch Hydroxypropyltrimonium Chloride
Stearalkonium Bentonite
Stearalkonium Chloride
Stearalkonium Hectorite
Stearamide AMP
Stearamidopropyl Dimethylamine
Steareth-100
Steareth-100/PEG-136/HDI Copolymer
Steareth-2
Steareth-20
Steareth-21
Steareth-30
Steareth-6
Stearyl Alcohol
Stearyl Dimethicone
Stearyl Stearate
Stevia Rebaudiana Extract
Stevia Rebaudiana Leaf Extract
Stevia Rebaudiana Leaf/Stem Extract
Styrene/Acrylates Copolymer
Styrene/Acrylates/Ammonium Methacrylate Copolymer
Styrene/Butadiene Copolymer
Succinoglycan
Sucralose
Sucrose; Sugar
Sucrose Acetate Isobutyrate
Sucrose Cocoate
Sucrose Distearate
Sucrose Laurate
Sucrose Stearate
Sucrose Tetrastearate Triacetate
Synthetic Beeswax
Synthetic Fluorphlogopite
Synthetic Japan Wax
Synthetic Wax
T-Butyl Alcohol
Talc; CI 77718
Tapioca Starch
Tartaric Acid
Taurine
TBHQ
TEA-Dodecylbenzenesulfonate
TEA-Lactate
TEA-Lauryl Sulfate
Terephthalylidene Dicamphor Sulfonic Acid
Terminalia Ferdinandiana Fruit Extract
Tetrahexyldecyl Ascorbate
Tetrahydroxypropyl Ethylenediamine
Tetrapotassium Pyrophosphate
Tetrasodium EDTA
Tetrasodium Etidronate
Tetrasodium Glutamate Diacetate
Tetrasodium Iminodisuccinate
Tetrasodium Pyrophosphate
Theobroma Cacao Extract
Theobroma Cacao Seed Butter; Cocoa Seed Butter; Cocoa Butter
Theobroma Grandiflorum Seed Butter
Thermus Thermophillus Ferment
Thioglycerin
Threonine
Tilia Cordata Flower Extract
Tin Oxide; CI 77861
Tocopheryl Linoleate
Tocotrienols
Toluene-2,5-Diamine
Toluene-2,5-Diamine Sulfate
Tranexamic Acid
Triacetin
Triacontanyl PVP
Tribehenin
Tributyl Citrate
Triclosan
Tridecane
Trideceth-10
Trideceth-12
Trideceth-2 Carboxamide MEA
Trideceth-3
Trideceth-5
Trideceth-6
Trideceth-7
Trideceth-9
Tridecyl Trimellitate
Triethanolamine
Triethoxycaprylylsilane
Triethyl Citrate
Triethylene Glycol
Triethylhexanoin
Trihydroxystearin
Triisostearin
Trilaureth-4 Phosphate
Trimethylpentanediol/Adipic Acid/Glycerin Crosspolymer
Trimethylpentanediyl Dibenzoate
Trimethylsiloxyphenyl Dimethicone
Trimethylsiloxysilicate
Triolein
Trisiloxane
Trisodium EDTA
Trisodium Ethylenediamine Disuccinate
Trisodium Phosphate
Triticum Vulgare Germ Extract
Triticum Vulgare Germ Oil
Triticum Vulgare Starch
Tropolone
Tyrosine
Ubiquinone
Undaria Pinnatifida Extract
Undecane
Undecylenoyl Glycine
Urtica Dioica Extract
Urtica Dioica Leaf Extract
Vaccinium Angustifolium Fruit Extract
Vaccinium Macrocarpon Fruit Extract
Vaccinium Macrocarpon Seed Oil
Vaccinium Myrtillus Fruit Extract
Valine
Vinyl Caprolactam/VP/Dimethylaminoethyl Methacrylate Copolymer
Vinyl Dimethicone/Methicone Silsesquioxane Crosspolymer
Viola Tricolor Extract
Vitis Vinifera Fruit Extract
Vitis Vinifera Seed Extract
Vitis Vinifera Seed Oil
Vitreoscilla Ferment
VP/Eicosene Copolymer
VP/Hexadecene Copolymer
VP/Methacrylamide/Vinyl Imidazole Copolymer
VP/VA Copolymer
Wheat Amino Acids
Whey Protein
Xylitol
Xylitylglucoside
Xylose
Yeast Extract
Zea Mays Oil
Zea Mays Starch; Corn Starch
Zinc Carbonate
Zinc Chloride
Zinc Citrate
Zinc Gluconate
Zinc Lactate
Zinc Neodecanoate
Zinc PCA
Zinc Pyrithione
Zinc Ricinoleate
Zinc Stearate
Zinc Sulfate
Zingiber Officinale Root Extract
"""

# 미국 표기의 색 이름 → 색소 번호. 같은 번호의 염이나 레이크는 가르지 않는다
US_COLORS = {
    "Red 4": "CI 14700",
    "Red 6": "CI 15850",
    "Red 7": "CI 15850",
    "Red 21": "CI 45380",
    "Red 22": "CI 45380",
    "Red 27": "CI 45410",
    "Red 28": "CI 45410",
    "Red 30": "CI 73360",
    "Red 33": "CI 17200",
    "Red 34": "CI 15880",
    "Red 36": "CI 12085",
    "Red 40": "CI 16035",
    "Yellow 5": "CI 19140",
    "Yellow 6": "CI 15985",
    "Yellow 10": "CI 47005",
    "Blue 1": "CI 42090",
    "Blue 2": "CI 73015",
    "Blue 4": "CI 42090",
    "Green 3": "CI 42053",
    "Green 5": "CI 61570",
    "Green 6": "CI 61565",
    "Orange 4": "CI 15510",
    "Orange 5": "CI 45370",
    "Violet 2": "CI 60725",
    "Ext. Violet 2": "CI 60730",
    "Acid Violet 43": "CI 60730",
    "Carmine": "CI 75470",
    "Ultramarines": "CI 77007",
    "Manganese Violet": "CI 77742",
    "Bismuth Oxychloride": "CI 77163",
    "Ferric Ferrocyanide": "CI 77510",
    "Ferric Ammonium Ferrocyanide": "CI 77510",
    "Chromium Oxide Greens": "CI 77288",
    "Chromium Hydroxide Green": "CI 77289",
    "Carbon Black": "CI 77266",
}

# dictionary.py에 있는 성분의 다른 나라 말과, 자주 나오는 잘못 적은 이름
OTHER_WORDS: dict[str, tuple[str, ...]] = {
    "Water": (
        "Purified Water",
        "Deionized Water",
        "Agua",
        "Acqua",
        "DM Water",
        "Wasser",
        "Aqua Purificata",
    ),
    "Glycerin": (
        "Glicerina",
        "Glicerol",
        "Vegetable Glycerin",
        "Glycérine",
    ),
    "Sodium Benzoate": (
        "Benzoato de Sódio",
        "Benzoato di Sodio",
    ),
    "Sodium Hydroxide": (
        "Hidróxido de Sódio",
        "Sodium Hydroxyde",
    ),
    "Citric Acid": (
        "Acido Citrico",
        "Acide Citrique",
    ),
    "Disodium EDTA": ("Edetato Dissódico",),
    "Phenoxyethanol": ("Fenoxietanol",),
    "Dimethicone": (
        "Dimeticona",
        "Dimeticone",
    ),
    "Mineral Oil": ("Huile Minérale",),
    "Tocopherol": ("Tocoferolo",),
    "Limonene": (
        "Limoneno",
        "Limonen",
    ),
    "Citronellol": ("Citronelol",),
    "Alpha-Isomethyl Ionone": ("Alpha-Isomethyl lonone",),
    "Iron Oxides": ("Iron Oxide",),
    "Tocopheryl Acetate": (
        "Tocopherol Acetate",
        "Vitamin E Acetate",
    ),
    "Xanthan Gum": (
        "Xantham Gum",
        "Xanthan",
    ),
    "Caprylic/Capric Triglyceride": ("Caprylic/Capric Triglycerides",),
    "Cocamidopropyl Betaine": (
        "Cocoamidopropyl Betaine",
        "Cocamidopropy Betaine",
    ),
    "Sodium Laureth Sulfate": (
        "Sodium Lauryl Ether Sulphate",
        "Sodium Lauryl Ether Sulfate",
    ),
    "Butyrospermum Parkii (Shea) Butter": (
        "Butyrospermum Parki (Shea) Butter",
        "Butyrospermum Parki Butter",
        "Beurre de Karité",
    ),
    "Cera Alba": ("Cera Alba / Beeswax / Cire dAbeille",),
    "Parfum": (
        "Parfums",
        "Profumo",
        "Fragancia",
        "Fragance",
        "Duftstoffe",
        "Natural Fragrance",
        "Naturally Derived Fragrance",
        "Fragrance Parfum",
        "Parfum Fragrance",
    ),
    "Alcohol": (
        "Alcool",
        "Alkohol",
    ),
    "Alcohol Denat.": (
        "SD Alcohol 40-B",
        "SD Alcohol 40",
        "SD Alcohol 39-C",
    ),
    "Stearic Acid": ("Acide Stéarique",),
    "Ethylhexylglycerin": ("Ethylhexyglycerin",),
}
