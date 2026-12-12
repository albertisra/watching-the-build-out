# Deep learning related work: self-supervised and temporal models for Sentinel time series
Status: draft   Retrieved: 2026-12-10   Author: literature-scout

Scope: models and prior work relevant to the deep learning track (`docs/dl_plan.md`): monthly 32 x 32 px chips, 118 months, S2 B02 B03 B04 B08 B11 B12 plus S1 VV VH, Apple M1 (8 GB) or free Colab/Kaggle GPU. Only pages I opened in this session are cited. Where a page did not state a value, the cell says "not stated" and the item is marked UNVERIFIED or (verify).

## Key facts

| # | Fact | Value | Source | Status |
|---|---|---|---|---|
| 1 | U-TAE: spatio-temporal encoder, 1.1M parameters, PASTIS semantic segmentation 63.1 % mIoU; code MIT; pretrained weights on Zenodo (records 5172293, 5172301) | MIT (code) | [1][2] | VERIFIED (weights licence on Zenodo not opened) |
| 2 | L-TAE: lightweight temporal attention; default train.py model about 150k parameters (L-TAE plus Pixel-Set Encoder); code MIT | MIT | [3] | VERIFIED |
| 3 | Presto: pixel time series transformer, about 0.40M parameters (Table 9), MAE objective, mask ratio 0.75, four structured masking strategies, 10 m, monthly S1 (VV, VH), S2 (10 bands), ERA5, NDVI, Dynamic World, SRTM, location; 21.5M pixel samples; 43.25 h on one V100 | MIT (repo) | [4][5] | VERIFIED |
| 4 | Presto repo accepts 1 to 24 timesteps, optional mask argument (1 = masked), start month; weights loaded from `data/default_models.pt`; repo page gives no separate weight licence | MIT (repo), weights terms not stated | [5] | VERIFIED (weights licence UNVERIFIED) |
| 5 | Galileo: sizes Nano 0.8M, Tiny 5.3M, Base 85.0M parameters; pretrained on 127,155 instances of 24 monthly steps x 96 x 96 px at 10 m; 200/259/573 H100 GPU-hours for 500 epochs; objective is dual global and local masked modelling (contrastive-style losses) | MIT (HF card and repo) | [6][7][8] | VERIFIED |
| 6 | Galileo input: `space_time_x [B,H,W,T,bands]`, `time_x`, `space_x`, `static_x`, per-group masks, `months [B,T]`; S1 VV VH and S2 bands except B1, B9, B10 plus NDVI are space-time inputs | MIT | [6][7] | VERIFIED |
| 7 | Galileo vs Presto on pixel time series linear probe (Table 6): Galileo-Tiny/Base match or beat Presto on 3 of 4 tasks; Presto best on Togo | n/a | [7] | VERIFIED |
| 8 | AnySat: 125M learnable parameters, JEPA objective, 11 projectors; S2 10 channels and S1 (VV, VH, ratio) at 10 m as T x C x H x W with day-of-year tensor; 50 % of timestamps masked in pretraining; about 1,760 H100 GPU-hours; only "base" weights; model card tag MIT; GitHub code MIT, weight licence not stated on the GitHub page | MIT (HF tag) | [9][10][11] | VERIFIED (tag), see licence note |
| 9 | Prithvi-EO-2.0: 300M and 600M parameter ViTs (a "100M" label appears once in the results, unexplained), MAE, 4 HLS timestamps (30 m, 224 x 224 crop), six bands B G R NIR SWIR1 SWIR2, no S1; about 21,000 GPU-hours for 300M; fine-tuning "single GPU" | Apache-2.0 (HF tag) | [12][13] | VERIFIED |
| 10 | SatMAE: MAE with temporal embedding and independent masking of patches across time; NeurIPS 2022 | not checked | [14] | VERIFIED (licence UNVERIFIED) |
| 11 | TSViT: temporal-then-spatial factorised transformer, acquisition-time positional encodings | not checked | [15] | VERIFIED (licence and weights UNVERIFIED) |
| 12 | SSL4EO-S12 pretrained models: MoCo, DINO, MAE, data2vec; ViT-S/16, ResNet; S2 L1C 13 bands, S1 2 bands, single date input; weights and dataset CC-BY-4.0, code Apache-2.0 | CC-BY-4.0 | [16][17] | VERIFIED |
| 13 | Clay: MAE, "expanded visual transformer ... temporal relations"; model card Apache-2.0; parameter count and input spec not stated on the card | Apache-2.0 | [18] | VERIFIED (details UNVERIFIED) |
| 14 | OlmoEarth v1 (Ai2, arXiv 2511.13655): encoder Nano 1.4M, Tiny 6.2M, Base 89M, Large 308M (v1.1 Nano 1.7M, Tiny 12.5M; v1.2 Small 35.6M); S1, S2, Landsat; trained with 3 to 12 timesteps; Latent MIM Lite objective; sinusoidal time embedding; Nano 1,149 H100-hours | OlmoEarth Artifact License (custom) | [19][20][21][22] | VERIFIED |
| 15 | OlmoEarth licence: free use, modification, redistribution; bans military/defence and extractive uses; downstream distribution must carry the restrictions; no commercial/non-commercial distinction | custom | [22][23] | VERIFIED |
| 16 | TerraMind 1.0 base: Apache-2.0, S2L2A/S2L1C/S1GRD/S1RTC/DEM/RGB, single timestep examples only, 196 patch tokens at 224 x 224 | Apache-2.0 | [24] | VERIFIED |
| 17 | Copernicus-FM: weights CC-BY-4.0; repo code Apache-2.0 with some third-party code under CC-BY-NC-4.0; badge "Code - Custom"; ICCV 2025 | CC-BY-4.0 (weights) | [25][26] | VERIFIED |
| 18 | ALISE (Dumeur et al. 2024): encoder for irregular, unaligned SITS, instance discrimination plus MAE | not checked | [27] | VERIFIED (abstract only) |
| 19 | MAESTRO (2025): MAE for multimodal, multitemporal, multispectral EO; code on GitHub (licence not stated on arXiv page) | unclear | [28] | VERIFIED (abstract only) |
| 20 | Kruitwagen et al. 2021 global PV dataset: CC BY 4.0, training polygons from OSM 2017, 68,661 predicted polygons, end of 2018; no Germany breakdown stated | CC BY 4.0 | [29] | VERIFIED |
| 21 | Krikau and Keller 2025: PV labels at 0.2 m, Hesse (automatic) and Hesse plus NRW (manual), no imagery, CC BY-SA 4.0 | CC BY-SA 4.0 | [30] | VERIFIED |
| 22 | Albert et al. (UBA), ISPRS 2025: ground-mounted PV spatial parameters from German orthophotos with SAM; paper CC BY 4.0, dataset licence not stated on the page | n/a | [31] | VERIFIED (dataset licence UNVERIFIED) |
| 23 | Plakman et al. 2022: object-based random forest on S1 and S2, Netherlands, producer accuracy 85.86 %, user accuracy 92.39 % for solar park objects | n/a | [32] | SECONDARY (search snippet and VU record, paper not opened) |
| 24 | Global Renewables Watch: 86,410 PV installations, quarterly high-resolution imagery Q4 2017 to Q2 2024, construction date estimated; imagery source and dataset licence not stated on arXiv page | n/a | [33] | VERIFIED (licence UNVERIFIED) |
| 25 | Temporal Cluster Matching: dates construction from Sentinel-2 time series using one-time footprint labels; tested on solar farms in India | n/a | [34][35] | VERIFIED |
| 26 | EUSPA (page 14 Nov 2025, modified 1 Dec 2025): Sentinel-2 detects PV construction start and progress for sites larger than 150 m2, test area 15 km2, built 2022 to 2024; no numeric accuracy | n/a | [36] | VERIFIED (secondary in nature: agency success story) |
| 27 | Spatial validation: Ploton 2020, Roberts 2017, Kattenborn 2022 show random CV is optimistic; Wadoux 2021 argues spatial CV is not a valid map-accuracy estimator | n/a | [37][38][39][40] | VERIFIED |

## Details

### 1. Temporal architectures

Input type decides what is usable with 32 x 32 chips and 118 months.

* **Patch/image time series encoders (supervised from scratch):** U-TAE [1] and L-TAE [3] are small (1.1M and about 0.15M parameters) and designed for PASTIS-style crop tasks. TSViT [15] factorises time then space. They ship as architectures, not general pretrained models for S1+S2 construction detection. U-TAE weights are crop-specific (PASTIS) and would only be a weak initialisation.
* **Pixel time series models:** Presto [4][5] (0.40M, pixel level, monthly, S1+S2, MAE). Pixel level means it embeds each pixel's series; chip-level features need pooling over the 32 x 32 pixels, which loses the spatial layout (a PV array is a spatial pattern). The paper says SatMAE-L is about 303M and ResNet-18 about 11.7M for contrast.
* **Space-time MAE/JEPA foundation models:** Galileo [6][7] (0.8M, 5.3M, 85M), AnySat [9][11] (125M), OlmoEarth [19][20] (1.4M to 308M), SatMAE [14], Prithvi-EO-2.0 [12][13], Clay [18], Copernicus-FM [25][26], TerraMind [24], SSL4EO-S12 backbones [16].
* **Irregular sampling:** ALISE [27], SatMAE temporal embedding [14], AnySat day-of-year tensor [10], OlmoEarth sinusoidal time embedding [19].

Compute (as stated by authors): Presto 43.25 h on one V100 [4]; Galileo 200 to 573 H100 GPU-hours for 500 epochs [7]; AnySat about 1,760 H100 GPU-hours [11]; Prithvi-EO-2.0 300M about 21,000 A100 GPU-hours [13]; OlmoEarth Nano 1,149 H100 hours [19]. Pretraining from scratch at these scales is outside our budget. Inference and fine-tuning of the small models are feasible on M1 or a free GPU (my judgement; no paper reports M1 numbers; UNVERIFIED).

Per-model notes for our data:

* Presto: 1 to 24 timesteps per call [5], band set includes B11 B12 (S2 10 bands) [4]. 118 months exceed 24, so windows are needed.
* Galileo: tokens for H, W, T and months index [6][7]. Pretraining crop 96 x 96 and 24 steps [7]. Patch size and minimum spatial size accepted: not stated on pages I opened (verify before using 32 x 32).
* AnySat: S2 as 10 bands (includes B8a) and S1 asc/desc inputs; "avoid having more than 1024 patches per tile" [10]. Tile extent times resolution must match across modalities [10]. B05 to B07, B8A are not in our chips (we have 6 bands), so missing bands must be zero-filled or the projector retrained.
* Prithvi-EO-2.0: 4 time steps, 30 m, 224 px, no SAR [12][13]. Poor match.
* Clay, TerraMind: example inputs are single timestep [24]; Clay card gives no spec [18].
* OlmoEarth: trained with 3 to 12 timesteps, each bandset can be absent for a sample [19]. Task fit for S1+S2 time series is the best of the large families, but licence is custom (see below).

### 2. Licence wording (exact where stated)

* Galileo HF card: "License: mit" [6]. Repo MIT [7].
* AnySat HF card: "License: mit" [11]; GitHub: code MIT, weights licence not stated on that page [10].
* Presto GitHub: MIT. Weights ship as `data/default_models.pt` per README; no weights-specific term stated [5].
* Prithvi-EO-2.0-300M HF: Apache-2.0 [12].
* Clay HF: Apache-2.0; documentation CC-BY, embeddings ODC-BY [18].
* SSL4EO-S12: "The dataset and pretrained model weights are released under the CC-BY-4.0 license." Code "Apache 2.0" [16].
* Copernicus-FM: weights CC-BY-4.0; repo code Apache 2.0 "with some third-party code under MIT or CC-BY-NC-4.0" [25]. Avoid the CC-BY-NC code parts.
* TerraMind 1.0 base: Apache-2.0 [24].
* OlmoEarth Artifact License [22][23]. Quoted: "Ai2 grants you permission, free of charge, to use the machine learning artifacts"; Section 2 excludes "Any military and defense-related applications and use cases" and "Any extractive activities, operations and use cases involving the removal of raw materials from the earth"; Section 3: "You will cite Ai2 as the source of the Artifacts in any distribution of Artifacts or Derivatives"; downstream distribution must "include and require the use restrictions in Section 2". No commercial/non-commercial clause. The model card also says use must follow Ai2's Responsible Use Guidelines [21] (guideline text not read).
  For us: non-commercial research and publishing results is allowed. If we publish fine-tuned weights in the public repository we must carry the Section 2 restrictions and cite Ai2. Our topic (energy infrastructure monitoring) is not on the exclusion list, but an ambiguity exists: grid or energy-sector use is not "extraction of raw materials" (my reading, not legal advice).
* Model licence does not override Copernicus data terms of the pretraining data; irrelevant to our use of weights.

### 3. Prior work: PV, BESS, construction monitoring

* **PV mapping:** Kruitwagen et al. 2021 (global, Sentinel-2 plus SPOT, data CC BY 4.0) [29]. Global Renewables Watch (quarterly, construction date) [33]. India dataset (Ortiz et al.) with 1,363 farms [41]. Netherlands object-based RF on S1+S2 (Plakman et al. 2022) [32]. Germany: orthophoto-based work only, such as Krikau and Keller labels [30] and UBA/SAM parameters [31]. I did not find a national Sentinel-based PV product for Germany in two searches; absence not proven (UNVERIFIED).
* **BESS:** I found no peer-reviewed paper detecting battery storage from Sentinel or aerial imagery in a standard and an extended web search. A ChemRxiv preprint measured the footprint of 44 MWh-scale BESS from satellite imagery (secondary, search snippet only, not opened) [42]. Treat "no prior remote-sensing detection of BESS" as UNVERIFIED; it is a plausible novelty claim but needs a dedicated search before being written in a paper.
* **Construction dating:** Temporal Cluster Matching on Sentinel-2 for solar farms in India [34][35]; EUSPA/EDP project reports Sentinel-2 detects PV construction start for sites above 150 m2 [36]. Neither is a change-point method with S1.
* **Open PV labels, Germany:** Krikau and Keller (CC BY-SA 4.0, labels only, Hesse and NRW, 0.2 m) [30]. Share-alike applies to derived label sets if redistributed. OSM-derived labels are ODbL (already in our rules; not re-verified here). MaStR terms are in other notes.

### 4. Missing months in MAE-style pretraining

* Presto: masking is part of pretraining (random, channel-group, contiguous timesteps, timesteps); encoder sees only unmasked tokens; PrestoR works with a subset of months [4]. Masked inputs via `mask` tensor [5].
* Galileo: per-token mask values 0/1/2 (seen, ignored by decoder, decoder query) and structured space/time masking [6]; random subsetting in space and time at pretraining [7]. Not described as cloud handling per se.
* SatMAE: masks patches independently across time to prevent copying [14].
* AnySat: 50 % of timestamps masked; missing modalities replaced by learned sensor-specific scalar [11].
* OlmoEarth: variable 3 to 12 timesteps and absent bandsets [19].
* ALISE: queries map irregular dates to a shared temporal space [27].
* Prithvi-EO-2.0: discards samples with more than 1 % missing or 20 % cloud and fills remainder by nearest neighbour [13]. This is the opposite of our rule (never interpolate) and shows that large models often avoid the problem by filtering.
* Gap filling with MAE objective: U-TILISE, Prithvi cloud-gap imputation, T-MAE (EGU 2026) appeared in search results only (secondary; not opened) [43].
* Design point: real cloud/snow gaps differ from random masks because they are autocorrelated in time and seasonal. Presto's contiguous-timestep masking is the closest published analogue.

### 5. Evaluation practice

* Ploton et al. 2020 (Nature Communications 11:4540): non-spatial validation suggested more than half of biomass variation explained; spatial validation showed almost no predictive power [37].
* Roberts et al. 2017 (Ecography 40:913-929): block CV "nearly universally more appropriate"; warns blocking can cause extrapolation [38].
* Kattenborn et al. 2022 (ISPRS Open J. 5:100018): random hold-out overestimated by up to 28 % vs spatially blocked; worse with smaller training sets [39].
* Wadoux et al. 2021 (Ecological Modelling 457:109692): "Spatial cross-validation is not the right way to evaluate map accuracy"; abstract not opened [40]. Counterpoint: design-based probability sampling for map accuracy. Our task is site classification with labelled sites, so the argument that spatial CV estimates map accuracy badly applies mainly to wall-to-wall mapping. State this explicitly.
* Meyer and Pebesma 2021 (area of applicability, Nature Communications): could not open the page; known only from a search summary (SECONDARY). (verify)

## (verify) items from KICKOFF.md

No (verify) items were in this brief. None checked.

## What this means for our method

1. **Best frozen/fine-tuned baselines** (rationale; see section 2 of the CSV for licences):
   a. **Galileo Nano or Tiny** (MIT, 0.8M/5.3M). Space-time input with explicit months and masks, S1+S2 native, monthly, designed for 10 m. Small enough for M1 8 GB. Adaptation: select 6 of the 10 S2 bands and zero or mask the others (use its token masks), map band order to its definition in `single_file_galileo.py`, use 12 or 24 month windows (pretraining used 24 [7]), sliding window over 118 months, then a temporal head. Check that 32 x 32 px and its patch size work (verify).
   b. **Presto** (MIT repo, 0.40M). Cheapest. Pixel-level, so pool over pixels or run on pixel subsets, plus a small spatial head. Max 24 timesteps [5]. Weights licence not separately stated (verify). Useful as the "pixel time series, no spatial context" ablation.
   c. **OlmoEarth Nano or Tiny** (custom licence, 1.4M/6.2M, v1.1 Tiny 12.5M). Best fit for variable timesteps and missing bandsets, S1+S2 native [19]. Accept the licence restrictions or drop it if the author does not want to carry them into the public repository. Input band names and patch size not checked (verify).
   AnySat (125M) and Prithvi-EO-2.0 (300M, 4 steps, no S1) are less suitable. Prithvi is out. AnySat is feasible for inference only and needs 10 S2 bands, of which we lack 4 (B05, B06, B07, B8A are not in our chips; I assume the band list from [10] and `docs/dl_plan.md`).
2. The planned small transformer with masked-month pretraining (D6) matches Presto/Galileo practice: mask ratio about 0.75 with structured masks in Presto [4]. Use contiguous-month masks as well as random masks, and add the real validity mask as always-masked tokens.
3. Never interpolate: Prithvi-style filtering and nearest-neighbour fill [13] should not be copied.
4. Foundation model weights were trained on global crop/land-cover mixes and 96 x 96 px or larger; expect frozen embeddings to carry little BESS signal. Report them as baselines, not as expected winners. Label efficiency curves (10, 25, 50, 100 %) are the right test.
5. Spatial CV with the existing blocks plus held-out fold 0 is consistent with [37][38][39]. Because pretraining corpora (Galileo, Presto, OlmoEarth use 2016 to 2024 global Sentinel data [7][19]) may contain our test locations unlabeled, note this as unavoidable pretraining overlap; it uses no labels but is worth stating.
6. BESS novelty claim and Germany PV Sentinel prior work need a dedicated search before use in a paper.

## Open questions

* Galileo and OlmoEarth minimum input size, patch size, and exact band definitions (not on pages read).
* Whether Presto's weights file carries any term beyond MIT.
* AnySat weight licence on GitHub versus HF tag MIT.
* U-TAE weights Zenodo licence, SatMAE/TSViT code and weight licences, Clay v1.5 parameter count: not checked.
* OlmoEarth Responsible Use Guidelines text.
* Meyer and Pebesma 2021 primary page.
* Existence of Sentinel-based BESS detection papers.
* Global Renewables Watch dataset licence and imagery source.

## Sources

1. U-TAE / PaPs repository (VSainteuf), https://github.com/VSainteuf/utae-paps, retrieved 2026-12-10.
2. Sainte Fare Garnot, Landrieu, "Panoptic Segmentation of SITS with Convolutional Temporal Attention Networks", arXiv 2107.07933 (v4 27 Jun 2022), https://arxiv.org/abs/2107.07933, retrieved 2026-12-10.
3. L-TAE repository, https://github.com/VSainteuf/lightweight-temporal-attention-pytorch, retrieved 2026-12-10 (paper arXiv 2007.00586 cited by the README).
4. Tseng et al., Presto, arXiv 2304.14065 (v4 5 Feb 2024), https://arxiv.org/html/2304.14065v4 and https://arxiv.org/abs/2304.14065, retrieved 2026-12-10.
5. Presto repository, https://github.com/nasaharvest/presto, retrieved 2026-12-10.
6. Galileo Hugging Face card, https://huggingface.co/nasaharvest/galileo, retrieved 2026-12-10.
7. Galileo repository https://github.com/nasaharvest/galileo and paper arXiv 2502.09356 (v3 4 Jun 2025), https://arxiv.org/html/2502.09356v3 (read first 100,000 characters only), retrieved 2026-12-10.
8. Galileo abstract, https://arxiv.org/abs/2502.09356, retrieved 2026-12-10.
9. AnySat paper, arXiv 2412.14123 (v3 9 May 2025), https://arxiv.org/abs/2412.14123, retrieved 2026-12-10.
10. AnySat repository, https://github.com/gastruc/AnySat, retrieved 2026-12-10.
11. AnySat Hugging Face card, https://huggingface.co/g-astruc/AnySat, retrieved 2026-12-10; parameter counts from https://arxiv.org/html/2412.14123v3, retrieved 2026-12-10.
12. Prithvi-EO-2.0-300M card, https://huggingface.co/ibm-nasa-geospatial/Prithvi-EO-2.0-300M, retrieved 2026-12-10.
13. Prithvi-EO-2.0 paper, arXiv 2412.02732 (v3 6 Mar 2026), https://arxiv.org/abs/2412.02732 and https://arxiv.org/html/2412.02732v3 (first 100,000 characters), retrieved 2026-12-10.
14. SatMAE, arXiv 2207.08051, https://arxiv.org/abs/2207.08051, retrieved 2026-12-10.
15. TSViT, arXiv 2301.04944, https://arxiv.org/abs/2301.04944, retrieved 2026-12-10.
16. SSL4EO-S12 repository, https://github.com/zhu-xlab/SSL4EO-S12, retrieved 2026-12-10.
17. SSL4EO-S12 paper, arXiv 2211.07044, https://arxiv.org/abs/2211.07044, retrieved 2026-12-10.
18. Clay model card, https://huggingface.co/made-with-clay/Clay, retrieved 2026-12-10.
19. OlmoEarth paper, arXiv 2511.13655 v1, https://arxiv.org/html/2511.13655v1, retrieved 2026-12-10 (first 100,000 characters).
20. OlmoEarth repository, https://github.com/allenai/olmoearth_pretrain, retrieved 2026-12-10.
21. OlmoEarth-v1-Nano card, https://huggingface.co/allenai/OlmoEarth-v1-Nano, retrieved 2026-12-10.
22. OlmoEarth licence (HF), https://huggingface.co/allenai/OlmoEarth-v1-Nano/blob/main/LICENSE.txt, retrieved 2026-12-10.
23. OlmoEarth licence (GitHub), https://raw.githubusercontent.com/allenai/olmoearth_pretrain/main/LICENSE, retrieved 2026-12-10.
24. TerraMind-1.0-base card, https://huggingface.co/ibm-esa-geospatial/TerraMind-1.0-base, retrieved 2026-12-10.
25. Copernicus-FM repository, https://github.com/zhu-xlab/Copernicus-FM, retrieved 2026-12-10.
26. Copernicus-FM paper, arXiv 2503.11849 (v3 31 Jul 2025), https://arxiv.org/abs/2503.11849, retrieved 2026-12-10.
27. Dumeur, Valero, Inglada, ALISE, arXiv 2407.08448, https://arxiv.org/abs/2407.08448, retrieved 2026-12-10.
28. MAESTRO, arXiv 2508.10894, https://arxiv.org/abs/2508.10894, retrieved 2026-12-10.
29. Kruitwagen et al., PV inventory dataset, Zenodo 5005868 (27 Oct 2021), https://zenodo.org/records/5005868, retrieved 2026-12-10.
30. Krikau and Keller, PV reference data, KIT RADAR4KIT / b2find record, https://b2find.eudat.eu/dataset/a788c3e6-6a4a-529e-97cc-92829fac155d, DOI https://doi.org/10.35097/ggptxqgmqqczjp7v, retrieved 2026-12-10.
31. Albert et al., ISPRS Archives XLVIII-4/W13 (2025), https://isprs-archives.copernicus.org/articles/XLVIII-4-W13-2025/17/2025/, retrieved 2026-12-10.
32. Plakman, Rosier, van Vliet 2022, GIScience & Remote Sensing 59(1), https://research.vu.nl/en/publications/solar-park-detection-from-publicly-available-satellite-imagery/ (found via search; not opened), SECONDARY.
33. Global Renewables Watch, arXiv 2503.14860, https://arxiv.org/abs/2503.14860, retrieved 2026-12-10.
34. Robinson et al., Temporal Cluster Matching, arXiv 2103.09787, https://arxiv.org/abs/2103.09787, retrieved 2026-12-10.
35. TCM solar application details from search snippet (secondary): https://arxiv.org/pdf/2103.09787.pdf.
36. EUSPA, "Copernicus for Solar", https://www.euspa.europa.eu/newsroom-events/success-stories/copernicus-solar-detecting-decentralised-generation-pv-construction, published 14 Nov 2025, modified 1 Dec 2025, retrieved 2026-12-10.
37. Ploton et al. 2020, Nat. Commun. 11:4540, via Europe PMC record, https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=DOI:10.1038/s41467-020-18321-y&format=json&resultType=core, retrieved 2026-12-10.
38. Roberts et al. 2017, Ecography 40:913, via Crossref, https://api.crossref.org/works/10.1111/ecog.02881, retrieved 2026-12-10.
39. Kattenborn et al. 2022, https://rsc4earth.de/publication/kattenborn-spatially-2022/ (group page, SECONDARY to the journal), retrieved 2026-12-10.
40. Wadoux et al. 2021, Crossref metadata, https://api.crossref.org/works/10.1016/j.ecolmodel.2021.109692, retrieved 2026-12-10 (abstract not retrieved).
41. Ortiz et al., India solar dataset, arXiv 2202.01340, https://arxiv.org/abs/2202.01340, retrieved 2026-12-10.
42. ChemRxiv "The role of energy density for grid-scale batteries" (2022), https://chemrxiv.org/doi/pdf/10.26434/chemrxiv-2022-5ddhs, seen only in search results, SECONDARY.
43. T-MAE (EGU26-8646), U-TILISE, Prithvi cloud-gap imputation (arXiv 2404.19609): seen only in search results, https://meetingorganizer.copernicus.org/EGU26/EGU26-8646.html, SECONDARY.
