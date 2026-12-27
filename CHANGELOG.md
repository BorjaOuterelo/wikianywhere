# Changelog

## [0.2.2](https://github.com/BorjaOuterelo/wikianywhere/compare/v0.2.1...v0.2.2) (2026-12-27)


### Bug Fixes

* read the properties of pages with Windows line ends ([#19](https://github.com/BorjaOuterelo/wikianywhere/issues/19)) ([56f4236](https://github.com/BorjaOuterelo/wikianywhere/commit/56f4236be84c30bc003dca9305da091d672882f7))


### Documentation

* show how to use Obsidian's own skills with the wiki ([#20](https://github.com/BorjaOuterelo/wikianywhere/issues/20)) ([0a304fc](https://github.com/BorjaOuterelo/wikianywhere/commit/0a304fcbe6d57ab1b97032ddcdd28c34050c2355))

## [0.2.1](https://github.com/BorjaOuterelo/wikianywhere/compare/v0.2.0...v0.2.1) (2026-12-26)


### Documentation

* add a Synology guide and answer common questions ([#16](https://github.com/BorjaOuterelo/wikianywhere/issues/16)) ([a37eddb](https://github.com/BorjaOuterelo/wikianywhere/commit/a37eddbd9540f639d2f320341d5aafc145bb4e17))
* give the registry entry a clearer title and an icon ([#18](https://github.com/BorjaOuterelo/wikianywhere/issues/18)) ([4f777f7](https://github.com/BorjaOuterelo/wikianywhere/commit/4f777f7c4ad66b363ce2f382cf74c88d55f108ff))

## [0.2.0](https://github.com/BorjaOuterelo/wikianywhere/compare/v0.1.0...v0.2.0) (2026-12-26)


### ⚠ BREAKING CHANGES

* `wiki_overview`, `read_notes` and `list_notes` are now `open_wiki`, `read_pages` and `list_pages`, and `apply_change` takes a `change_id`. The server and its skills must be updated together.

### Features

* let anyone add a wiki engine, and add our own ([#10](https://github.com/BorjaOuterelo/wikianywhere/issues/10)) ([6ba5da9](https://github.com/BorjaOuterelo/wikianywhere/commit/6ba5da9a9dd2458b491cb3a074d6d03ada510dab))


### Bug Fixes

* **plain:** let several processes open a new search index ([#13](https://github.com/BorjaOuterelo/wikianywhere/issues/13)) ([260f728](https://github.com/BorjaOuterelo/wikianywhere/commit/260f728bd70559acb9ba3f938d9e2ef8b1845a20))
* **plugin:** keep download commands out of the bundled guide ([#8](https://github.com/BorjaOuterelo/wikianywhere/issues/8)) ([8c26eb6](https://github.com/BorjaOuterelo/wikianywhere/commit/8c26eb60201f2f7e1f27f19602c12ccbe2e3c939))
* **plugin:** let each user add their own server address ([#6](https://github.com/BorjaOuterelo/wikianywhere/issues/6)) ([e599396](https://github.com/BorjaOuterelo/wikianywhere/commit/e599396ea474713c691b1d9cc45fc2c877b83d00))


### Documentation

* add rules for coding agents ([#11](https://github.com/BorjaOuterelo/wikianywhere/issues/11)) ([303013c](https://github.com/BorjaOuterelo/wikianywhere/commit/303013cbf430038de5f9aa47e53bf4bb9a2bc399))
* **privacy:** say that the plugin stores no address ([#9](https://github.com/BorjaOuterelo/wikianywhere/issues/9)) ([6edd8ed](https://github.com/BorjaOuterelo/wikianywhere/commit/6edd8ed6786d1c776bc694c910f810dfbdf0e86f))

## 0.1.0 (2026-12-24)


### ⚠ BREAKING CHANGES

* rename the project to wikianywhere
* **cli:** rename sign-out-all to disconnect-all

### Features

* **app:** serve MCP over HTTP with OAuth and a login page ([f447726](https://github.com/BorjaOuterelo/wikianywhere/commit/f4477266d256665a3802c105fe010a293d594f70))
* **auth:** add single-owner OAuth provider ([6a16e5d](https://github.com/BorjaOuterelo/wikianywhere/commit/6a16e5da1e55a2507ed31077f03467d5357668ac))
* **changes:** preview and apply one validated change ([c693a36](https://github.com/BorjaOuterelo/wikianywhere/commit/c693a369419bb029a878cdf1e7bd8c7b71c572de))
* **cli:** add serve, stdio, init, doctor and credential commands ([d3d976b](https://github.com/BorjaOuterelo/wikianywhere/commit/d3d976b1efffdd6097d49d7a7f99097771f40ab4))
* **cli:** add sign-out-all to disconnect lost devices ([dd09fc6](https://github.com/BorjaOuterelo/wikianywhere/commit/dd09fc63acfc1ac762899f3a61c27a39eba1e57e))
* **config:** validate settings from the environment ([fd24a50](https://github.com/BorjaOuterelo/wikianywhere/commit/fd24a5053f40cd9c8b04cfb3aed0e51e6c73a63c))
* **core:** compute canonical source IDs in the core's process ([2e548d4](https://github.com/BorjaOuterelo/wikianywhere/commit/2e548d4b48cfa0a05924f8d1f672f51a2490e627))
* **core:** run the vendored claude-obsidian command line ([b808a68](https://github.com/BorjaOuterelo/wikianywhere/commit/b808a68cd3eabcd4034383f0b2b4890921458ddb))
* **deploy:** add a compose file with tunnel and sync profiles ([915ad64](https://github.com/BorjaOuterelo/wikianywhere/commit/915ad646432129bc85f8df2cf3c15f04e4b04c27))
* log requests and accept a final slash in the address ([0dd7b73](https://github.com/BorjaOuterelo/wikianywhere/commit/0dd7b73b32d948b07c0accae1cb2a52dde669922))
* match the local lint, routing and replay options ([d470399](https://github.com/BorjaOuterelo/wikianywhere/commit/d47039993e273d4505cea2d8e0ec29fcb0942a25))
* **plugin:** add a Claude Code plugin that connects to a server and helps deploy it ([0fc261c](https://github.com/BorjaOuterelo/wikianywhere/commit/0fc261c224157df5c115cbc17703d17476753a8f))
* prepare for Claude's directory and the MCP Registry ([#4](https://github.com/BorjaOuterelo/wikianywhere/issues/4)) ([b60b74f](https://github.com/BorjaOuterelo/wikianywhere/commit/b60b74f34cb2fc7307797ad9ef168960c6e29513))
* run claude-obsidian's other operations on the server ([6f127fd](https://github.com/BorjaOuterelo/wikianywhere/commit/6f127fda535950d9d2857374a2f5638f8d08e109))
* **search:** query the core's BM25 index and keep it fresh ([10d220d](https://github.com/BorjaOuterelo/wikianywhere/commit/10d220d31aef55f57880358d2db3117c448419c3))
* **server:** expose the wiki as eight MCP tools ([3dd7bc1](https://github.com/BorjaOuterelo/wikianywhere/commit/3dd7bc140a62131b6bd067c152748adc5724d572))
* **skills:** adapt four claude-obsidian skills to MCP tools ([d738f00](https://github.com/BorjaOuterelo/wikianywhere/commit/d738f007221a61a43db400d84193744d00072ebc))
* **skills:** file new pages where the filing mode puts them ([ed30153](https://github.com/BorjaOuterelo/wikianywhere/commit/ed3015375849645c057bffaaee0512fc880eb001))
* **skills:** serve 13 of claude-obsidian's 15 skills ([8e6bb75](https://github.com/BorjaOuterelo/wikianywhere/commit/8e6bb75068c0bcb8b1d80ac77e9a5b53af4b1aa1))
* **vault:** add confined read access to shared folders ([ddf29d6](https://github.com/BorjaOuterelo/wikianywhere/commit/ddf29d6f0f3fab3f5c15449959251b279e736a07))


### Bug Fixes

* **auth:** close the database explicitly ([8fc3772](https://github.com/BorjaOuterelo/wikianywhere/commit/8fc37723dc72044a7e1a6dda8943757fc5e9906a))
* **auth:** limit request bodies and warn about local programs at sign-in ([7230986](https://github.com/BorjaOuterelo/wikianywhere/commit/72309864bf122a9dbfc713e31d1a9630225b89ae))
* **plugin:** bring the guide and a README inside the plugin ([#5](https://github.com/BorjaOuterelo/wikianywhere/issues/5)) ([f7b4b6f](https://github.com/BorjaOuterelo/wikianywhere/commit/f7b4b6f53d029bd3f84754533a1da2df98fbfdf0))
* **skills:** match upstream's trust and trigger rules ([6c06f48](https://github.com/BorjaOuterelo/wikianywhere/commit/6c06f48bd8dbf231e269de3fc28a25299b3dece7))
* **vault:** accept a trailing slash when listing a folder ([87e41a9](https://github.com/BorjaOuterelo/wikianywhere/commit/87e41a918f3d8cb1b382721585ae441e78bd2025))


### Documentation

* add contributing, security and conduct policies ([76ad2e7](https://github.com/BorjaOuterelo/wikianywhere/commit/76ad2e71812436d89cd391f0c7cf28379176ab15))
* add design and architecture decision records ([8501825](https://github.com/BorjaOuterelo/wikianywhere/commit/8501825da8d6c00a5000270aa5ed48e5e860a267))
* add the user guide, threat model and maintenance guides ([0ac050d](https://github.com/BorjaOuterelo/wikianywhere/commit/0ac050dc6523f3d21f043c82b37af3180d25569f))
* draw how it works on the front page ([d89ece9](https://github.com/BorjaOuterelo/wikianywhere/commit/d89ece9f0f93445015c0564afe6233afde852d92))
* explain how to use a Synology reverse proxy ([149b2bf](https://github.com/BorjaOuterelo/wikianywhere/commit/149b2bf711e8f62da976bbbe803a89855730cd81))
* explain the MCP tools and the Skills extension ([4948ab6](https://github.com/BorjaOuterelo/wikianywhere/commit/4948ab69aad32dbc9b75f161e705aab03d1e3d29))
* say that claude.ai has been tried ([831c84d](https://github.com/BorjaOuterelo/wikianywhere/commit/831c84d1d8d46b25f4267e55f52fd9555ac4fb5e))
* say that the phone app has been tried ([e0b9835](https://github.com/BorjaOuterelo/wikianywhere/commit/e0b98354c960e5afa65193ff27606eeb60bcc47a))
* say whose trademarks we mention ([5ca867c](https://github.com/BorjaOuterelo/wikianywhere/commit/5ca867c2bbfee0547ae42a7c0f5cd12ec4b36c1b))
* update the tested status ([1abd65b](https://github.com/BorjaOuterelo/wikianywhere/commit/1abd65b33abceb4dd2d9b0681a2b3b8ab0a35b4b))


### Code Refactoring

* **cli:** rename sign-out-all to disconnect-all ([83e384c](https://github.com/BorjaOuterelo/wikianywhere/commit/83e384c32f02469759a4ed930ad9bd55ccc5d2d4))
* rename the project to wikianywhere ([90ee2b2](https://github.com/BorjaOuterelo/wikianywhere/commit/90ee2b267c069ab5be474efc997fbe016e391a20))
