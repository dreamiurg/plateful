# Changelog

## [1.2.0](https://github.com/dreamiurg/plateful/compare/v1.1.2...v1.2.0) (2026-11-30)


### Features

* ballpark print time without a slicer, shown on the result screen ([#14](https://github.com/dreamiurg/plateful/issues/14)) ([65bd753](https://github.com/dreamiurg/plateful/commit/65bd753423882809856ec619ad540e43aa5a2025))


### Bug Fixes

* **web:** darker part colour in the light theme so parts read on the plate ([#15](https://github.com/dreamiurg/plateful/issues/15)) ([35b003c](https://github.com/dreamiurg/plateful/commit/35b003c4bdfb09a8fcc7148ee7af514f10eaaa03))
* **web:** name links home, GitHub is labelled, the command wraps, and Cancel becomes a stop that keeps the layout ([#12](https://github.com/dreamiurg/plateful/issues/12)) ([b73bfaa](https://github.com/dreamiurg/plateful/commit/b73bfaa234d487111692cb79fcc91719241c2354))

## 1.1.2 (2026-11-30)


### Features

* --printer moves a project to another Bambu Lab printer; --by-layer switches a by-object one ([317c0f5](https://github.com/dreamiurg/plateful/commit/317c0f5a52054539eaceebd6a4e58486b999bd53))
* algorithms as plug-ins behind --algo, with an auto mode ([68d11c2](https://github.com/dreamiurg/plateful/commit/68d11c2c635d74ac85f536d983ce087658abcebc))
* auto picks the overlap algorithm ([e155f35](https://github.com/dreamiurg/plateful/commit/e155f35fcfcc50e21f1c38c404bec513fd649f6c))
* **bench:** tournament that ranks algorithms on one fixed instance set ([8d75b31](https://github.com/dreamiurg/plateful/commit/8d75b31cdcb91eba9b761dcdaeccb968861bb543))
* **engine:** place() and insert_on(angles=), as agreed for the experiments ([223b2b4](https://github.com/dreamiurg/plateful/commit/223b2b434fd1ca6c82c89e4b8c37f548d6cc64c0))
* ga_rr, ga for three quarters of the time and then rr from ga's best layout ([0f99725](https://github.com/dreamiurg/plateful/commit/0f99725f963a9813301cf93e2bac0a44c0a47b7f))
* ga, a biased random-key genetic algorithm (from exp-ga), on the tiered engine ([355cf26](https://github.com/dreamiurg/plateful/commit/355cf26f02f3790d75d9290065fa5e6be01514cc))
* nest, holes first (from exp-holes), on the tiered engine; rr can start from a given layout ([d54a4d9](https://github.com/dreamiurg/plateful/commit/d54a4d9517d11388a53d067c521247c69ad364cd))
* overlap, sparrow-style overlap minimisation (from exp-overlap), on the tiered engine ([114337e](https://github.com/dreamiurg/plateful/commit/114337e56bb682039bb6ea07181290f83d9385c4))
* plateful, a plate packer for Bambu Studio projects ([242d68f](https://github.com/dreamiurg/plateful/commit/242d68fe67298307fe1b8a17132ccaac7e2edb8a))
* try-it web page running plateful under Pyodide, deployed to GitHub Pages ([c04afd2](https://github.com/dreamiurg/plateful/commit/c04afd2fbca3a401b6b8c9f9cb5c7a98d36456ae))
* web glue for the printer picker and the by-layer switch, and tests for both ([469b4ee](https://github.com/dreamiurg/plateful/commit/469b4eedf508ac4ad98fe0ccaf5d2b8e13519bba))
* **web:** Barlow typography, demo and call to action in the first screen, quieter details ([#5](https://github.com/dreamiurg/plateful/issues/5)) ([d1a17d9](https://github.com/dreamiurg/plateful/commit/d1a17d91168166bba0ccb91e4641d1fc547e649e))
* **web:** five-page flow with moving parts, printer moves and by-layer switch in the glue ([fc9306e](https://github.com/dreamiurg/plateful/commit/fc9306ebf570fc1d8f8620f3bbfb75ee783690e6))
* **web:** keep traced outlines so a fresh worker need not trace again ([b4c28e4](https://github.com/dreamiurg/plateful/commit/b4c28e47a3ebf805af92838d98a76ef2dbc9698a))
* **web:** live three-way animation on the Welcome page ([f3a6b0e](https://github.com/dreamiurg/plateful/commit/f3a6b0edcd2a97d8712cb8ae8ef1bad8ac46f92a))
* **web:** parts move from their old place to their new one ([6c85d44](https://github.com/dreamiurg/plateful/commit/6c85d4490853170f1be88b204f0ba7da79649e57))
* **web:** printer picker, by-object choice and printer moves on the page ([938280b](https://github.com/dreamiurg/plateful/commit/938280beb112630528e059249363c1b5b3714763))
* **web:** progress bar with counts and elapsed time, and Cancel ([f74fc95](https://github.com/dreamiurg/plateful/commit/f74fc95e846db82fbdfdafa1eaf4a29690e13338))
* **web:** redesign as five pages with the actions beside the plates ([2a3ddbf](https://github.com/dreamiurg/plateful/commit/2a3ddbfb9fe0e141537712dcce2d134d61e60ba1))
* **web:** result with the time saved and settings on one screen; clearer first screen ([#8](https://github.com/dreamiurg/plateful/issues/8)) ([aeffb28](https://github.com/dreamiurg/plateful/commit/aeffb28abaf50308fd4165727e5f05a6a279317c))
* **web:** single-window app layout with plate viewer ([a354c19](https://github.com/dreamiurg/plateful/commit/a354c19417c257692f001cf4f79d4a659b5805f1))
* **web:** wizard steps, centred plate area, sturdier error and cancel paths ([d348710](https://github.com/dreamiurg/plateful/commit/d348710a2389d00ed9c41650075dd90af0293d43))


### Bug Fixes

* **bench:** tournament survives a case with no placements; summary skips tournament files ([f4ed93c](https://github.com/dreamiurg/plateful/commit/f4ed93c7c2d0527192a9bc8f1db16a607e2e3d25))
* move projects saved before per-variant process values; list printers by name ([bfb99ec](https://github.com/dreamiurg/plateful/commit/bfb99ecc6bd6d15f5040a8675697532830d76c70))
* nozzle state for the H3C's nozzle rack, so a project moved to it slices ([9166470](https://github.com/dreamiurg/plateful/commit/91664705f63aaaa3f9433e4e25c3072c4bc95b80))
* review fixes for printer moves ([aa90da4](https://github.com/dreamiurg/plateful/commit/aa90da447d08eedaa949aa4dc600a45671999321))
* **web:** calm message when Python does not load, AA primary in dark, centred last plate row ([10a9641](https://github.com/dreamiurg/plateful/commit/10a964124e00a05997aee9042fe4b0564ec56f26))
* **web:** keep the uvx command inside its column so the page does not scroll sideways ([#6](https://github.com/dreamiurg/plateful/issues/6)) ([4a6c710](https://github.com/dreamiurg/plateful/commit/4a6c710f657847d3f981ee9b2a2cc227ba786d78))
* **web:** own theme storage key; wrap long file names ([8261142](https://github.com/dreamiurg/plateful/commit/82611428a14fd954596c828faaf9593f7b0ab68c))
* **web:** plain Download result button, steps without numbers, Open another file as buttons ([#4](https://github.com/dreamiurg/plateful/issues/4)) ([21cc674](https://github.com/dreamiurg/plateful/commit/21cc674ae3f13c11609bffdd7683934169356e6f))
* **web:** version the worker, glue and wheel URLs by commit so a cached earlier deploy never mixes with a new page ([553f474](https://github.com/dreamiurg/plateful/commit/553f47443455a97fa6e599ff0e7b26172cd57fa8))
* write the prime tower spot for every plate the packed copy adds ([7ff98bc](https://github.com/dreamiurg/plateful/commit/7ff98bc241530163d0ef29f7c02518ba2b3baf3a))


### Performance Improvements

* 2 mm coarse proposer ([81cc999](https://github.com/dreamiurg/plateful/commit/81cc999ecf33ebeb6b2ea2bf9a160c803cd25f48))
* coarse padded tight raster, single-thread float32 FFTs, cached mask spectra, rotation pruning ([fb68fc9](https://github.com/dreamiurg/plateful/commit/fb68fc9747db22370bbea426726ab39e3aa76e5d))
* coarse proposer, coarse optimist room test, fine tight raster only where needed ([0723081](https://github.com/dreamiurg/plateful/commit/07230817875c25fce03a344e57e0142de52717c3))
* drop rotation pruning (no gain measured) ([a0f15a2](https://github.com/dreamiurg/plateful/commit/a0f15a2288e952a9cd9c48bfaa1a8b631bc7535c))
* **engine:** check 48 proposals per raster and slide up to 4 mm ([e472205](https://github.com/dreamiurg/plateful/commit/e472205fca43bf7ede83c7c92cbbc57a2e501d7e))


### Reverts

* drop ga_rr, it tied ga on every quick-set instance (38 plates each) ([2c96044](https://github.com/dreamiurg/plateful/commit/2c960443ed34d4a629baaffee7f6ea2ca2b96775))
* drop nest; on the tiered engine rr matches its BentoBox win at 20 s and it won no plate on the quick set ([3e63905](https://github.com/dreamiurg/plateful/commit/3e639057e67510b9f4d2bca98dbecef684f233e4))


### Documentation

* --algo replaces --strategy in the README ([bff9938](https://github.com/dreamiurg/plateful/commit/bff99385f7509a0e6ed1f5051a132004fbf2c166))
* --printer and --by-layer in Options and the FAQ ([46fa34c](https://github.com/dreamiurg/plateful/commit/46fa34c7d24253cdea68ac4bcb6615a4a0c1e2e4))
* calm README with the Dummy 13 animation, night-run numbers and the live try-it link ([b8ebd48](https://github.com/dreamiurg/plateful/commit/b8ebd48bb1ae662a5069cefce039781b097a42a8))
* data for the live three-way animation on the try-it page ([3d8cb1d](https://github.com/dreamiurg/plateful/commit/3d8cb1d7e8f5920a15b9acd47097a54801a24d2f))
* **engine:** describe the four rasters ([0c31774](https://github.com/dreamiurg/plateful/commit/0c31774e40c10f33ddb44d4d2908341c70dd4275))
* explain plate arrangement with the Dummy 13 example ([a8fe5ee](https://github.com/dreamiurg/plateful/commit/a8fe5eeeae3642702b8f9e357c95ebeb5c6680c5))
* grammar in image sources ([ab021a7](https://github.com/dreamiurg/plateful/commit/ab021a7d95990b966005702e37326668e9476334))
* one-screen README, details moved to docs/ pages ([1d7c0c7](https://github.com/dreamiurg/plateful/commit/1d7c0c7f8991a4f5c69df582a9bf24ac27c20262))
* README for hobbyists with Bambu Studio renders, before and after ([814a0d0](https://github.com/dreamiurg/plateful/commit/814a0d0480228886a58a1579d2d53fff2e2810f2))
* README leads with the three-way Orca / Bambu / plateful animation; drop the older two-way one ([e4e09c6](https://github.com/dreamiurg/plateful/commit/e4e09c6d02b28e0de31bc94a7d7576ef47c65f72))
* record README artwork handoff ([5607ae0](https://github.com/dreamiurg/plateful/commit/5607ae094a02a93806bcb1c06e98a4fb5fe35ac9))
* show six Catan bases fitting on one plate ([1062238](https://github.com/dreamiurg/plateful/commit/1062238031db26cce5c756955a6fbdaee7d4c09d))
* three-way animation of Orca Slicer, Bambu Studio and plateful ([85af930](https://github.com/dreamiurg/plateful/commit/85af930131f1799f8bbfc8d7e896a2b8867df3f9))
* update README handoff and Pages check ([169730f](https://github.com/dreamiurg/plateful/commit/169730f77f9cdcff8b4379167d926ba0f699b06e))
* use placeholder paths in the benchmark and image instructions ([9abe36a](https://github.com/dreamiurg/plateful/commit/9abe36af97e2642c46ac1b99b08c9a6238d847a7))
* **web:** name the demo as the real Dummy 13 action figure and link its model page ([#7](https://github.com/dreamiurg/plateful/issues/7)) ([ea59bd9](https://github.com/dreamiurg/plateful/commit/ea59bd9169c7f3f202be422b568302c8b77ec3a3))
* **web:** the product is Plateful in the page's visible text ([042b888](https://github.com/dreamiurg/plateful/commit/042b888448c88be55029117ceebf601b29654313))
* write Plateful with a capital P in the generated pictures ([863dcde](https://github.com/dreamiurg/plateful/commit/863dcde7d09e12a4b0510a94451b3be8df85b2ef))
* write the product name as Plateful ([8e4cf8f](https://github.com/dreamiurg/plateful/commit/8e4cf8f46d3213bc42f49429e004a3aa51485f34))
