# Changelog

## [1.5.1](https://github.com/Jx-study/metis-gomoku/compare/v1.5.0...v1.5.1) (2026-12-25)


### Bug Fixes

* **search:** play the longest-surviving move when the search runs out of nodes ([669abdd](https://github.com/Jx-study/metis-gomoku/commit/669abdd7636ce6881b291a46d8581e293de03752))
* **search:** play the longest-surviving move when the search runs out of nodes ([a69c7e8](https://github.com/Jx-study/metis-gomoku/commit/a69c7e801c85d2b6f05d551b19b6c6d70638e480))

## [1.5.0](https://github.com/Jx-study/metis-gomoku/compare/v1.4.0...v1.5.0) (2026-12-25)


### Features

* **perf:** lower the AI node limit to 450,000 ([c955f70](https://github.com/Jx-study/metis-gomoku/commit/c955f70305b8f9ca51cc2ba97dc26c8e5a5b8255))
* **perf:** rewrite the search with threat defences and exact node limits ([3de06ba](https://github.com/Jx-study/metis-gomoku/commit/3de06ba0825812fd991158c2b1dc8041ec55c69c))
* **search:** replace fixed depth with a node-limited selective search ([9e32481](https://github.com/Jx-study/metis-gomoku/commit/9e324812d2de5e9404a68b7ed42f26c7eb022a1d))

## [1.4.0](https://github.com/Jx-study/metis-gomoku/compare/v1.3.1...v1.4.0) (2026-12-24)


### Features

* **eval:** score positions with a threat table ([08bcdb9](https://github.com/Jx-study/metis-gomoku/commit/08bcdb9edc3fab679682f28ec1e2c12a31519b06))

## [1.3.1](https://github.com/Jx-study/metis-gomoku/compare/v1.3.0...v1.3.1) (2026-12-24)


### Bug Fixes

* **_bench:** include stdbool.h in the generated profiler source ([5728330](https://github.com/Jx-study/metis-gomoku/commit/5728330f924e592371253460ef6defea2bf841f5))
* **_bench:** include stdbool.h in the generated profiler source ([667a07a](https://github.com/Jx-study/metis-gomoku/commit/667a07af5f54d85ba9273f63941c8befadf48302))

## [1.3.0](https://github.com/Jx-study/metis-gomoku/compare/v1.2.1...v1.3.0) (2026-12-24)


### Features

* **_bench:** record per-move time and node counts in selfplay ([5fae477](https://github.com/Jx-study/metis-gomoku/commit/5fae477f1544afb880e66e5a2c579d21008d9000))
* **Gomoku:** cap AI thinking time with a node limit ([ed26767](https://github.com/Jx-study/metis-gomoku/commit/ed26767df2c8d6d591f020bbbc5d2a86c808dc12))
* **search:** cap miniMax with an optional per-move node limit ([de6b780](https://github.com/Jx-study/metis-gomoku/commit/de6b780c3c9eece63c0d67f959681aa6656bbf0a))
* **search:** detect forced four wins at leaf nodes ([6c7f9a2](https://github.com/Jx-study/metis-gomoku/commit/6c7f9a2e004b8481b3d1650025eacdc6ac1ceb3a))
* **search:** make the AI stronger and limit its thinking time ([d1ea49c](https://github.com/Jx-study/metis-gomoku/commit/d1ea49c5934ec190324679181d7267cb088edf50))
* **web:** cap AI thinking time with a node limit ([d733174](https://github.com/Jx-study/metis-gomoku/commit/d73317424ab5d317567e19f71df464143a64d544))


### Performance Improvements

* **movegen:** select only the searched moves instead of sorting all ([50ff9de](https://github.com/Jx-study/metis-gomoku/commit/50ff9dec9160a56a0fe27d65445f549612b3528a))
* **search:** add aspiration windows and depth-1 reverse futility ([dba8c97](https://github.com/Jx-study/metis-gomoku/commit/dba8c97d74415a1c8689a1267bb40e63941a13e2))
* **search:** probe later moves with a null window (PVS) ([0c7c5e6](https://github.com/Jx-study/metis-gomoku/commit/0c7c5e6eb4aca871a7f08b4d2464d4511b4c5653))
* **search:** stop deepening once a forced win is found ([f8f3497](https://github.com/Jx-study/metis-gomoku/commit/f8f349763135813a47207a8737d731f4f8a44061))
* **search:** try killer moves before other quiet candidates ([5af9e53](https://github.com/Jx-study/metis-gomoku/commit/5af9e53ef61d20635e20c41f2a44da4b6e42cfac))
* **vcf:** cap root VCF time and remember failed positions ([638b928](https://github.com/Jx-study/metis-gomoku/commit/638b928c24af182d829f64330e18c8ed666db4eb))


### Bug Fixes

* **_bench:** count every board access in budget automatically ([e2b3155](https://github.com/Jx-study/metis-gomoku/commit/e2b31557c6d7beef6418617edb1ffb3cfed51608))
* **movegen:** let white see its own overline wins ([06af0be](https://github.com/Jx-study/metis-gomoku/commit/06af0be992fea724dee0eba82dd08932be733faf))
* **movegen:** make black block white overline wins ([d117bb8](https://github.com/Jx-study/metis-gomoku/commit/d117bb86b6e032fa60097b3a6c79da7b0a2c2a25))
* **search:** search the whole board instead of the root bounds ([7a8e8e6](https://github.com/Jx-study/metis-gomoku/commit/7a8e8e6e6da51f76bfdfe23516d5674d175c0e7a))
* **selfplay:** let five win over overline in the match referee ([7df3465](https://github.com/Jx-study/metis-gomoku/commit/7df3465e3880421ec1518742e729fc0ecca452cd))
* **ui:** show sub-second totals on the player clocks ([bfa8b8f](https://github.com/Jx-study/metis-gomoku/commit/bfa8b8f0144a8bfc7ae25a68558e78b2821f3a5c))
* **ui:** show sub-second totals on the player clocks ([a128b7e](https://github.com/Jx-study/metis-gomoku/commit/a128b7e5088c840a6e96d5b216f2f793e139efa6))
* **web:** keep the board square in Safari ([#26](https://github.com/Jx-study/metis-gomoku/issues/26)) ([f12f824](https://github.com/Jx-study/metis-gomoku/commit/f12f8241a4b081f6ba2453c96e3ddd2aa8fe4071))

## [1.2.1](https://github.com/Jx-study/metis-gomoku/compare/v1.2.0...v1.2.1) (2026-12-23)


### Features

* add web scaffold and WASM engine worker ([98a1d2a](https://github.com/Jx-study/metis-gomoku/commit/98a1d2acae68e957d8ad2b55a91899f3b17af03e))
* **GameController:** replace foul penalties with placement hints ([ae60ce1](https://github.com/Jx-study/metis-gomoku/commit/ae60ce109dd9d04fd550ef58363ee9f780b633bc))
* **gomoku_ui:** restyle the board to match the web version ([2d9c2de](https://github.com/Jx-study/metis-gomoku/commit/2d9c2de1e90f4f3d93213655cfb96e8a0997951e))
* **styles:** enhance responsive design with CSS variables and improved spacing ([5ee89ca](https://github.com/Jx-study/metis-gomoku/commit/5ee89ca21cb590441a307f518ff208049239da97))
* **web:** add browser version on GitHub Pages ([fd4c4d2](https://github.com/Jx-study/metis-gomoku/commit/fd4c4d2dbfa01026c017289817e5d25c812a0f08))
* **web:** add the playable board UI ([89c4ef6](https://github.com/Jx-study/metis-gomoku/commit/89c4ef67143af80ecd9b67e64131ea92d0a89e16))
* **web:** port game flow to TypeScript and handle engine failures ([95c8e01](https://github.com/Jx-study/metis-gomoku/commit/95c8e01671ae1c6c404589f8c491144619703785))
* **web:** redesign the game screen and replace foul penalties with placement hints ([5234bfe](https://github.com/Jx-study/metis-gomoku/commit/5234bfea8997ecc4e9c67c082b6901ca7cc61627))
* **web:** redesign the game screen in a warm wood theme ([8800406](https://github.com/Jx-study/metis-gomoku/commit/8800406fa9a8368139752ce28a842490ae39020c))


### Miscellaneous

* **release:** set next version to 1.2.1 ([fa3af82](https://github.com/Jx-study/metis-gomoku/commit/fa3af826abda2ff1870a94c6e4fb835a8e073e0f))

## [1.2.0](https://github.com/Jx-study/metis-gomoku/compare/v1.1.1...v1.2.0) (2026-10-24)


### Features

* **_bench:** add vs_brain harness against Piskvork engines ([bbb983f](https://github.com/Jx-study/metis-gomoku/commit/bbb983f7ed1d8659838d675faa4b1d79e2c8ac08))
* **Gomoku:** replace graphics.py UI with pygame-ce ([2812645](https://github.com/Jx-study/metis-gomoku/commit/2812645bbba7642b7e4f6c85318b1dc35b7816b9))
* **Gomoku:** replace graphics.py UI with pygame-ce renderer ([ec0c22e](https://github.com/Jx-study/metis-gomoku/commit/ec0c22ead1adb26681d7295b43d0daefd6025d15))


### Bug Fixes

* **gomoku_ui:** skip hover preview outside opening box and ignore posts after quit ([0da54ae](https://github.com/Jx-study/metis-gomoku/commit/0da54ae8fc6d98e7c38bb4bfbffdf2aca92a8134))
* **Gomoku:** restore foul and retry counters on undo and end game on AI errors ([28b1f72](https://github.com/Jx-study/metis-gomoku/commit/28b1f72fc855df4e4e526a84b085e14a355f279b))

## [1.1.1](https://github.com/Jx-study/gomoku_AI/compare/v1.1.0...v1.1.1) (2026-09-29)


### Bug Fixes

* **Gomoku:** hide console window in Windows builds ([8c4cd66](https://github.com/Jx-study/gomoku_AI/commit/8c4cd6696bae2175b264befe9d221a300cabc79e))
* **lines:** stop counting a three whose straight-four spot makes five ([3567007](https://github.com/Jx-study/gomoku_AI/commit/35670079de810fbd8579db3d9ae30486dbc1155b))

## [1.1.0](https://github.com/Jx-study/gomoku_AI/compare/v1.0.0...v1.1.0) (2026-09-25)


### Features

* **eval:** tune evaluate weights via Texel self-play ([0573329](https://github.com/Jx-study/gomoku_AI/commit/0573329a1bec4b38511e8324dc91773e9e7cad08))


### Performance Improvements

* **build:** compile the engine with -O2 by default ([1e29d93](https://github.com/Jx-study/gomoku_AI/commit/1e29d93fbee87834517395b2129f0cf01d3e4e5e))
* **types:** raise white search depth from 7 to 9 ([e149b0b](https://github.com/Jx-study/gomoku_AI/commit/e149b0bfc47cf89a530d7d244390876d41173077))


### Bug Fixes

* **Gomoku:** write player_wins.log only under GOMOKU_DEV ([7a443e6](https://github.com/Jx-study/gomoku_AI/commit/7a443e6fed7d19dc001092d295b67104ff1753b8))
* **workflow:** release-please packaging trigger ([407f1fd](https://github.com/Jx-study/gomoku_AI/commit/407f1fd839ba12d942ae5967f1a317faad12882e))

## 1.0.0 (2026-09-18)


### Features

* add automated Windows release build on version tags ([d80723c](https://github.com/Jx-study/gomoku_AI/commit/d80723ccb41fb2572afc01a43067361d9b2f3f3b))
* **ai:** split three-level patterns by straight-four reachability ([5e1c852](https://github.com/Jx-study/gomoku_AI/commit/5e1c852f2a8c3c1848fcaccb5d92cca715c670c3))
* **bench:** add bench.py as the single entry point ([c167fc9](https://github.com/Jx-study/gomoku_AI/commit/c167fc9c15cb0fa68f681bb9ab00a4f177b76ce7))
* **bench:** add deterministic cell-access counter ([e702e10](https://github.com/Jx-study/gomoku_AI/commit/e702e100553131639a028df6e4ee4ed539e76900))
* **bench:** count stoneList walks in checkNow ([e3e58fd](https://github.com/Jx-study/gomoku_AI/commit/e3e58fd8eddce6ab6061af50e4e73fda3731d45f))
* **bench:** expand selfplay opening pool to 104 RIF openings ([36bc929](https://github.com/Jx-study/gomoku_AI/commit/36bc929a49ae19e2cf6e5ebea45ed45c7ae6d087))
* **bench:** measure the incremental index cost model ([fa2dd9f](https://github.com/Jx-study/gomoku_AI/commit/fa2dd9fb307ed5f295de4e590fc1d117065b44f5))
* **bench:** track box scans and candidate hits ([1330838](https://github.com/Jx-study/gomoku_AI/commit/13308381d7686886a02ef5454eaf42c2dfc81e72))
* **lines:** recognize double-three only when two threes can advance ([2cb9e67](https://github.com/Jx-study/gomoku_AI/commit/2cb9e67f026006746358cbc5748bb051897e1c91))
* **search:** add VCF forcing-win search ([2eb2624](https://github.com/Jx-study/gomoku_AI/commit/2eb26244a322d56e0b5c88c45b4cf40a3ad32a48))


### Performance Improvements

* **ai:** add neighbor-count table and skip checkLine for five-in-a-row checks ([4540c36](https://github.com/Jx-study/gomoku_AI/commit/4540c369e8baad056188ac4349d76c082e6d313e))
* **ai:** cache encodeWindow results in an incremental window index ([991c5ed](https://github.com/Jx-study/gomoku_AI/commit/991c5ed0f77c26eabd961b3ac97471ad4675954d))
* **ai:** change the order of conditions to optimize performance ([aff1ff2](https://github.com/Jx-study/gomoku_AI/commit/aff1ff2d2f47488989b2ebfc3fbf40057fd52547))
* **ai:** read five/overline codes from patternTable in judgeMove and winsAt ([bb50a8b](https://github.com/Jx-study/gomoku_AI/commit/bb50a8b34fc13f4fbf566916dcab731a9bfa4211))
* **ai:** replace endGame full-board scan with single-point judgeMove ([5661f36](https://github.com/Jx-study/gomoku_AI/commit/5661f36b4ab04d27c73f0b18e90ef662ae7406f5))
* **ai:** walk stoneList instead of the box scan in checkNow ([b0d5702](https://github.com/Jx-study/gomoku_AI/commit/b0d570238ac76528005404b4438eb1e01d299875))
* eliminate per-node malloc in sortMoves by using caller-provided stack buffer ([1601efd](https://github.com/Jx-study/gomoku_AI/commit/1601efd480f2b634cb512a9a731bfe23cce663a4))
* replace linear-probe transposition table with always-replace and bitmask indexing ([9b295c8](https://github.com/Jx-study/gomoku_AI/commit/9b295c88547b261dd05463c496953727880c896c))


### Bug Fixes

* **ai:** count fours per direction and pin the remaining double-three gaps ([c708f13](https://github.com/Jx-study/gomoku_AI/commit/c708f134ce090f6633a357cd4d884af1597e67c2))
* **ai:** detect five and overline by direct run length ([561326a](https://github.com/Jx-study/gomoku_AI/commit/561326a340616cd6c6536ce6e6a23e9ff9cfdd72))
* **ai:** return a legal move from aiRound opening branches ([0b8f806](https://github.com/Jx-study/gomoku_AI/commit/0b8f8061007f0907ac706a3529faf2016cb4ef64))
* **ai:** score spaced-five points in quickEvaluate ([8b67df6](https://github.com/Jx-study/gomoku_AI/commit/8b67df634bf29d6fbcb60fc09dc66e8c95870ef3))
* **bench:** write the generated worker as UTF-8 ([8a93af8](https://github.com/Jx-study/gomoku_AI/commit/8a93af88dbb3bf72847eee1623ebdd3beb1049fb))
* **board:** correct 0-indexed bounds and align board size across C and Python ([71cf94f](https://github.com/Jx-study/gomoku_AI/commit/71cf94f4c1e29158a769508520ecc0c20e796b65))
* correct 0-indexed board bounds and unify board size across C and Python ([199d7f9](https://github.com/Jx-study/gomoku_AI/commit/199d7f9b84c22bd226ed489b6ffb073ea099287e))
* correct Zobrist index off-by-one, remove debug printf, and add depth-based win/loss scoring in miniMax ([9c1623d](https://github.com/Jx-study/gomoku_AI/commit/9c1623d472433138d5dfb202ec01b4be9b5c4a72))
* **eval:** classify line shapes by RIF definitions ([4fe8943](https://github.com/Jx-study/gomoku_AI/commit/4fe89438e2b4ff151ca3913aa6cd2ee773d1815e))
* **Gomuko:** resolve the shared library path relative to the script ([267e2f9](https://github.com/Jx-study/gomoku_AI/commit/267e2f906e0f8d3da6bc3b3475ac3e5f948123d5))
* **pattern:** guard makesFive against overline false positives ([be0b7a9](https://github.com/Jx-study/gomoku_AI/commit/be0b7a973f9ec19e5451eb558dfcbc85429a5cc2))
* **release:** drop tag prefix and build all three platforms ([12a1d38](https://github.com/Jx-study/gomoku_AI/commit/12a1d38fdfec528f71d38f922cae3c3047f5d0a2))
* **release:** drop tag prefix and build all three platforms ([b2ccc8b](https://github.com/Jx-study/gomoku_AI/commit/b2ccc8bce1e1d33596d80d9d68ef8b6bfc05dfe8))
* **search:** exempt forcing moves from candidate truncation ([54ae9b2](https://github.com/Jx-study/gomoku_AI/commit/54ae9b256713932b27244acbfe00fe5d3af029c4))
* **state:** extract GameState and keep turn order tied to the board ([ebce0c8](https://github.com/Jx-study/gomoku_AI/commit/ebce0c8e277e1dbae36003b13d9e2f431f6ed177))
* **window_index:** keep the debug DLL and driver per-process ([644b49f](https://github.com/Jx-study/gomoku_AI/commit/644b49fa2584582f41a28982795b846d633182ef))
* **workflow:** Grant issue write access for release-please ([e935113](https://github.com/Jx-study/gomoku_AI/commit/e935113073c1e8023cdc8fe259ce8d8a127e6f45))
* **zobrist:** recompute key from board at search entry ([fde2069](https://github.com/Jx-study/gomoku_AI/commit/fde206975c82c95e06ef0c0602350103f86c0659))
* **zobrist:** restore full 64-bit key entropy and consistent index order ([42332f1](https://github.com/Jx-study/gomoku_AI/commit/42332f1dcdb222c3edd7c61ff9dacd08a4490d3f))

## 1.0.0 (2026-09-18)


### Features

* add automated Windows release build on version tags ([d80723c](https://github.com/Jx-study/gomoku_AI/commit/d80723ccb41fb2572afc01a43067361d9b2f3f3b))
* **ai:** split three-level patterns by straight-four reachability ([5e1c852](https://github.com/Jx-study/gomoku_AI/commit/5e1c852f2a8c3c1848fcaccb5d92cca715c670c3))
* **bench:** add bench.py as the single entry point ([c167fc9](https://github.com/Jx-study/gomoku_AI/commit/c167fc9c15cb0fa68f681bb9ab00a4f177b76ce7))
* **bench:** add deterministic cell-access counter ([e702e10](https://github.com/Jx-study/gomoku_AI/commit/e702e100553131639a028df6e4ee4ed539e76900))
* **bench:** count stoneList walks in checkNow ([e3e58fd](https://github.com/Jx-study/gomoku_AI/commit/e3e58fd8eddce6ab6061af50e4e73fda3731d45f))
* **bench:** expand selfplay opening pool to 104 RIF openings ([36bc929](https://github.com/Jx-study/gomoku_AI/commit/36bc929a49ae19e2cf6e5ebea45ed45c7ae6d087))
* **bench:** measure the incremental index cost model ([fa2dd9f](https://github.com/Jx-study/gomoku_AI/commit/fa2dd9fb307ed5f295de4e590fc1d117065b44f5))
* **bench:** track box scans and candidate hits ([1330838](https://github.com/Jx-study/gomoku_AI/commit/13308381d7686886a02ef5454eaf42c2dfc81e72))
* **lines:** recognize double-three only when two threes can advance ([2cb9e67](https://github.com/Jx-study/gomoku_AI/commit/2cb9e67f026006746358cbc5748bb051897e1c91))
* **search:** add VCF forcing-win search ([2eb2624](https://github.com/Jx-study/gomoku_AI/commit/2eb26244a322d56e0b5c88c45b4cf40a3ad32a48))


### Performance Improvements

* **ai:** add neighbor-count table and skip checkLine for five-in-a-row checks ([4540c36](https://github.com/Jx-study/gomoku_AI/commit/4540c369e8baad056188ac4349d76c082e6d313e))
* **ai:** cache encodeWindow results in an incremental window index ([991c5ed](https://github.com/Jx-study/gomoku_AI/commit/991c5ed0f77c26eabd961b3ac97471ad4675954d))
* **ai:** change the order of conditions to optimize performance ([aff1ff2](https://github.com/Jx-study/gomoku_AI/commit/aff1ff2d2f47488989b2ebfc3fbf40057fd52547))
* **ai:** read five/overline codes from patternTable in judgeMove and winsAt ([bb50a8b](https://github.com/Jx-study/gomoku_AI/commit/bb50a8b34fc13f4fbf566916dcab731a9bfa4211))
* **ai:** replace endGame full-board scan with single-point judgeMove ([5661f36](https://github.com/Jx-study/gomoku_AI/commit/5661f36b4ab04d27c73f0b18e90ef662ae7406f5))
* **ai:** walk stoneList instead of the box scan in checkNow ([b0d5702](https://github.com/Jx-study/gomoku_AI/commit/b0d570238ac76528005404b4438eb1e01d299875))
* eliminate per-node malloc in sortMoves by using caller-provided stack buffer ([1601efd](https://github.com/Jx-study/gomoku_AI/commit/1601efd480f2b634cb512a9a731bfe23cce663a4))
* replace linear-probe transposition table with always-replace and bitmask indexing ([9b295c8](https://github.com/Jx-study/gomoku_AI/commit/9b295c88547b261dd05463c496953727880c896c))


### Bug Fixes

* **ai:** count fours per direction and pin the remaining double-three gaps ([c708f13](https://github.com/Jx-study/gomoku_AI/commit/c708f134ce090f6633a357cd4d884af1597e67c2))
* **ai:** detect five and overline by direct run length ([561326a](https://github.com/Jx-study/gomoku_AI/commit/561326a340616cd6c6536ce6e6a23e9ff9cfdd72))
* **ai:** return a legal move from aiRound opening branches ([0b8f806](https://github.com/Jx-study/gomoku_AI/commit/0b8f8061007f0907ac706a3529faf2016cb4ef64))
* **ai:** score spaced-five points in quickEvaluate ([8b67df6](https://github.com/Jx-study/gomoku_AI/commit/8b67df634bf29d6fbcb60fc09dc66e8c95870ef3))
* **bench:** write the generated worker as UTF-8 ([8a93af8](https://github.com/Jx-study/gomoku_AI/commit/8a93af88dbb3bf72847eee1623ebdd3beb1049fb))
* **board:** correct 0-indexed bounds and align board size across C and Python ([71cf94f](https://github.com/Jx-study/gomoku_AI/commit/71cf94f4c1e29158a769508520ecc0c20e796b65))
* correct 0-indexed board bounds and unify board size across C and Python ([199d7f9](https://github.com/Jx-study/gomoku_AI/commit/199d7f9b84c22bd226ed489b6ffb073ea099287e))
* correct Zobrist index off-by-one, remove debug printf, and add depth-based win/loss scoring in miniMax ([9c1623d](https://github.com/Jx-study/gomoku_AI/commit/9c1623d472433138d5dfb202ec01b4be9b5c4a72))
* **eval:** classify line shapes by RIF definitions ([4fe8943](https://github.com/Jx-study/gomoku_AI/commit/4fe89438e2b4ff151ca3913aa6cd2ee773d1815e))
* **Gomuko:** resolve the shared library path relative to the script ([267e2f9](https://github.com/Jx-study/gomoku_AI/commit/267e2f906e0f8d3da6bc3b3475ac3e5f948123d5))
* **pattern:** guard makesFive against overline false positives ([be0b7a9](https://github.com/Jx-study/gomoku_AI/commit/be0b7a973f9ec19e5451eb558dfcbc85429a5cc2))
* **search:** exempt forcing moves from candidate truncation ([54ae9b2](https://github.com/Jx-study/gomoku_AI/commit/54ae9b256713932b27244acbfe00fe5d3af029c4))
* **state:** extract GameState and keep turn order tied to the board ([ebce0c8](https://github.com/Jx-study/gomoku_AI/commit/ebce0c8e277e1dbae36003b13d9e2f431f6ed177))
* **window_index:** keep the debug DLL and driver per-process ([644b49f](https://github.com/Jx-study/gomoku_AI/commit/644b49fa2584582f41a28982795b846d633182ef))
* **workflow:** Grant issue write access for release-please ([e935113](https://github.com/Jx-study/gomoku_AI/commit/e935113073c1e8023cdc8fe259ce8d8a127e6f45))
* **zobrist:** recompute key from board at search entry ([fde2069](https://github.com/Jx-study/gomoku_AI/commit/fde206975c82c95e06ef0c0602350103f86c0659))
* **zobrist:** restore full 64-bit key entropy and consistent index order ([42332f1](https://github.com/Jx-study/gomoku_AI/commit/42332f1dcdb222c3edd7c61ff9dacd08a4490d3f))
