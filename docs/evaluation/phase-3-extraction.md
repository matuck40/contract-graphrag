# Phase 3: extraction evaluation against CUAD

Spec 8.3, measurement 1. 30 contracts, extraction model `gpt-5.4-mini`, generated 2026-12-07 by `uv run python -m contract_graphrag.evaluation.extraction_eval`.

Each graph is normalized as the load writes it to Neo4j, then compared field by field with the CUAD annotations in `master_clauses.csv`. Precision: of the facts extracted, the share CUAD also has. Recall: of the facts CUAD has, the share extracted. Counts are summed over all contracts first.

| Field | Precision | Recall | Matched | Extra | Missed |
|---|---|---|---|---|---|
| parties | 97% | 90% | 57 | 2 | 6 |
| agreement_date | 90% | 79% | 19 | 2 | 5 |
| effective_date | 100% | 91% | 21 | 0 | 2 |
| expiration_date | 100% | 25% | 3 | 0 | 9 |
| governing_law | 100% | 100% | 24 | 0 | 0 |
| clauses | 64% | 87% | 159 | 91 | 23 |

Not measured: whom a clause binds or benefits (`BINDS`, `BENEFITS`). CUAD says which clause categories a contract has, not their direction; only the hand-written Vitamin Shoppe graph (spec 4.6) checks those.

## Extraction health

- Facts dropped by the checks (quote not in its chunk, unknown party, value not in its quote): 564 of 1284 (44%).
- Duplicate entity rate: 2 of 31 parties (6%) are in a candidate pair (names at least 85% alike, or one inside the other):
  - VerticalNet Enterprises LLC / VerticalNet, Inc.

## Per contract

Extra: extracted, not in CUAD. Missed: in CUAD, not extracted.

- `BELLRINGBRANDS,INC_02_07_2020-EX-10.18-MASTER SUPPLY AGREEMENT`
  - expiration_date: extra -; missed ['2024-10-31']
  - clauses: extra ['Exclusivity', 'Minimum Commitment', 'Post-Termination Services', 'Price Restrictions', 'Termination For Convenience', 'Warranty Duration']; missed -
- `BellringBrandsInc_20190920_S-1_EX-10.12_11817081_EX-10.12_Manufacturing Agreement1`
  - clauses: extra ['Change Of Control', 'Exclusivity', 'Ip Ownership Assignment', 'Non-Compete', 'Termination For Convenience', 'Volume Restriction', 'Warranty Duration']; missed -
- `BellringBrandsInc_20190920_S-1_EX-10.12_11817081_EX-10.12_Manufacturing Agreement2`: all fields match
- `BellringBrandsInc_20190920_S-1_EX-10.12_11817081_EX-10.12_Manufacturing Agreement3`
  - parties: extra -; missed ['heritage and premier']
  - clauses: extra ['Minimum Commitment']; missed -
- `BellringBrandsInc_20190920_S-1_EX-10.12_11817081_EX-10.12_Manufacturing Agreement4`: all fields match
- `BravatekSolutionsInc_20170418_8-K_EX-10.1_10205739_EX-10.1_Reseller Agreement`
  - parties: extra -; missed ['bravatek solutions']
  - agreement_date: extra -; missed ['2017-04-07']
- `CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement1`
  - parties: extra -; missed ['cardlytics']
  - agreement_date: extra -; missed ['2010-11-04']
  - clauses: extra ['Covenant Not To Sue', 'Exclusivity', 'Non-Compete', 'Price Restrictions', 'Revenue/Profit Sharing']; missed -
- `CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement2`
  - parties: extra ['enter company name']; missed ['supplier']
  - clauses: extra ['Price Restrictions']; missed -
- `CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement3`
  - agreement_date: extra ['2011-03-03']; missed ['2011-03-04']
- `CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement4`
  - clauses: extra -; missed ['Warranty Duration']
- `ChinaRealEstateInformationCorp_20090929_F-1_EX-10.32_4771615_EX-10.32_Content License Agreement`
  - clauses: extra ['Ip Ownership Assignment', 'Non-Disparagement', 'Revenue/Profit Sharing', 'Termination For Convenience', 'Third Party Beneficiary']; missed ['Most Favored Nation']
- `FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT`
  - clauses: extra ['Termination For Convenience']; missed -
- `FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT_AMENDMENT`: all fields match
- `FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT_POWEROF`
  - parties: extra -; missed ['federated investment management']
  - clauses: extra ['Cap On Liability', 'Post-Termination Services', 'Uncapped Liability']; missed -
- `FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT_SECONDAMENDMENT`: all fields match
- `GSVINC_05_15_1998-EX-10-SPONSORSHIP AGREEMENT`
  - clauses: extra ['Exclusivity', 'Joint Ip Ownership', 'No-Solicit Of Customers', 'Non-Transferable License', 'Post-Termination Services', 'Termination For Convenience', 'Uncapped Liability']; missed ['Non-Compete']
- `INTELLIGENTHIGHWAYSOLUTIONS,INC_01_18_2018-EX-10.1-Strategic Alliance Agreement`
  - effective_date: extra -; missed ['2018-01-10']
  - clauses: extra ['Exclusivity']; missed ['Minimum Commitment']
- `ImpresseCorp_20000322_S-1A_EX-10.11_5199234_EX-10.11_Co-Branding Agreement`
  - expiration_date: extra -; missed ['2001-06-03']
  - clauses: extra ['Price Restrictions', 'Third Party Beneficiary']; missed ['License Grant', 'Non-Compete']
- `InvendaCorp_20000828_S-1A_EX-10.2_2588206_EX-10.2_Co-Branding Agreement`
  - clauses: extra ['Exclusivity', 'Price Restrictions', 'Termination For Convenience', 'Warranty Duration']; missed ['Affiliate License-Licensee', 'Non-Compete']
- `LEJUHOLDINGSLTD_03_12_2014-EX-10.34-INTERNET CHANNEL COOPERATION AGREEMENT`
  - agreement_date: extra -; missed ['2010-04-29']
  - effective_date: extra -; missed ['2010-04-29']
  - expiration_date: extra -; missed ['2014-08-01']
  - clauses: extra ['Cap On Liability', 'License Grant', 'Non-Disparagement', 'Post-Termination Services', 'Price Restrictions', 'Revenue/Profit Sharing', 'Termination For Convenience']; missed ['Non-Compete']
- `LeadersonlineInc_20000427_S-1A_EX-10.8_4991089_EX-10.8_Co-Branding Agreement`
  - clauses: extra ['Change Of Control', 'Exclusivity', 'Ip Ownership Assignment', 'Non-Disparagement', 'Post-Termination Services', 'Third Party Beneficiary']; missed ['Non-Compete']
- `LejuHoldingsLtd_20140121_DRS (on F-1)_EX-10.26_8473102_EX-10.26_Content License Agreement1`
  - clauses: extra ['Competitive Restriction Exception', 'Non-Disparagement', 'Price Restrictions', 'Termination For Convenience', 'Third Party Beneficiary']; missed ['Affiliate License-Licensee', 'Most Favored Nation']
- `LejuHoldingsLtd_20140121_DRS (on F-1)_EX-10.26_8473102_EX-10.26_Content License Agreement2`
  - clauses: extra ['Third Party Beneficiary']; missed -
- `N2KINC_10_16_1997-EX-10.16-SPONSORSHIP AGREEMENT`
  - expiration_date: extra -; missed ['1999-09-23']
  - clauses: extra ['Post-Termination Services', 'Termination For Convenience']; missed ['Uncapped Liability']
- `NETGROCERINC_07_31_1998-EX-10.15-SPONSORSHIP AGREEMENT`
  - expiration_date: extra -; missed ['1999-12-15']
  - clauses: extra ['Change Of Control', 'Exclusivity', 'Post-Termination Services', 'Termination For Convenience', 'Volume Restriction']; missed ['Audit Rights', 'Competitive Restriction Exception', 'Non-Compete']
- `NeoformaInc_19991202_S-1A_EX-10.26_5224521_EX-10.26_Co-Branding Agreement`
  - expiration_date: extra -; missed ['2001-11-19']
  - clauses: extra ['No-Solicit Of Customers', 'Price Restrictions', 'Rofr/Rofo/Rofn', 'Termination For Convenience', 'Third Party Beneficiary']; missed ['Uncapped Liability', 'Volume Restriction']
- `PaperexchangeComInc_20000322_S-1A_EX-10.4_5202103_EX-10.4_Co-Branding Agreement`
  - agreement_date: extra ['1999-09-30']; missed -
  - expiration_date: extra -; missed ['2003-09-30']
  - clauses: extra ['Joint Ip Ownership', 'Third Party Beneficiary']; missed ['Minimum Commitment', 'Volume Restriction']
- `SIBANNAC,INC_12_04_2017-EX-2.1-Strategic Alliance Agreement`
  - expiration_date: extra -; missed ['2018-11-30']
  - clauses: extra ['Exclusivity']; missed ['Minimum Commitment']
- `VERTICALNETINC_04_01_2002-EX-10.19-MAINTENANCE AND SUPPORT AGREEMENT`
  - parties: extra ['verticalnet enterprises']; missed ['vertical enterprises llc formerly known as tradeum inc which d b a verticalnet solutions']
  - expiration_date: extra -; missed ['2003-03-31']
  - clauses: extra ['Exclusivity', 'Ip Ownership Assignment', 'Non-Disparagement', 'Post-Termination Services', 'Termination For Convenience', 'Third Party Beneficiary', 'Uncapped Liability']; missed ['Unlimited/All-You-Can-Eat-License', 'Volume Restriction']
- `VITAMINSHOPPECOMINC_09_13_1999-EX-10.26-SPONSORSHIP AGREEMENT`
  - agreement_date: extra -; missed ['1998-09-23']
  - clauses: extra ['Audit Rights', 'Exclusivity', 'Non-Compete', 'Non-Transferable License', 'Post-Termination Services', 'Revenue/Profit Sharing', 'Volume Restriction']; missed -
