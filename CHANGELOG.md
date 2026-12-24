# Changelog

## 0.1.0 (2026-12-24)


### ⚠ BREAKING CHANGES

* rename the project to wikianywhere
* **cli:** rename sign-out-all to disconnect-all

### Features

* **app:** serve MCP over HTTP with OAuth and a login page ([c38e101](https://github.com/BorjaOuterelo/wikianywhere/commit/c38e1010dd4119e7699c9afde2da3854c750364f))
* **auth:** add single-owner OAuth provider ([27a495a](https://github.com/BorjaOuterelo/wikianywhere/commit/27a495aed4027e49235778634edf88e2ecec7f5e))
* **changes:** preview and apply one validated change ([b72edc5](https://github.com/BorjaOuterelo/wikianywhere/commit/b72edc572fdd5ef4611d1fddaacf8ea2c6794640))
* **cli:** add serve, stdio, init, doctor and credential commands ([4a03a6c](https://github.com/BorjaOuterelo/wikianywhere/commit/4a03a6cf9dbcfb8f3caa619f6b203c651bbb7bbc))
* **cli:** add sign-out-all to disconnect lost devices ([9bbb128](https://github.com/BorjaOuterelo/wikianywhere/commit/9bbb128adb3bdb0d9abd2985a2737a4880bc9fc8))
* **config:** validate settings from the environment ([4bd1188](https://github.com/BorjaOuterelo/wikianywhere/commit/4bd1188b6838b56d58f57043dfca3356c7ed729e))
* **core:** compute canonical source IDs in the core's process ([5f020b2](https://github.com/BorjaOuterelo/wikianywhere/commit/5f020b2b7f3064b98a21b83921b391cad2fa21de))
* **core:** run the vendored claude-obsidian command line ([538a29a](https://github.com/BorjaOuterelo/wikianywhere/commit/538a29a1b6d4b1b66c6ae2921cc91c5bf853a079))
* **deploy:** add a compose file with tunnel and sync profiles ([0185035](https://github.com/BorjaOuterelo/wikianywhere/commit/0185035e328e0e7e69591ae750c2e5d2d0102d3a))
* log requests and accept a final slash in the address ([2335aba](https://github.com/BorjaOuterelo/wikianywhere/commit/2335ababad70b2f97bfc189d11b8257f1fd1d151))
* match the local lint, routing and replay options ([ff42708](https://github.com/BorjaOuterelo/wikianywhere/commit/ff42708c146f77abfec4a1976256c502a3d4b6d1))
* **plugin:** add a Claude Code plugin that connects to a server and helps deploy it ([f4f0738](https://github.com/BorjaOuterelo/wikianywhere/commit/f4f07384f5ea26b131d9caf9139a7d24635f6fe7))
* run claude-obsidian's other operations on the server ([d99252c](https://github.com/BorjaOuterelo/wikianywhere/commit/d99252c4ef399ec17b2ade4578107e889a1a6030))
* **search:** query the core's BM25 index and keep it fresh ([b5b0248](https://github.com/BorjaOuterelo/wikianywhere/commit/b5b0248621202e2f63b6d9844459ac3644527340))
* **server:** expose the wiki as eight MCP tools ([69bf891](https://github.com/BorjaOuterelo/wikianywhere/commit/69bf8918760e9aa7603fa72d3db96bd56dd7351e))
* **skills:** adapt four claude-obsidian skills to MCP tools ([8e77030](https://github.com/BorjaOuterelo/wikianywhere/commit/8e77030053f1a9e8bb3fa45de1226d2abd407356))
* **skills:** file new pages where the filing mode puts them ([ca601d3](https://github.com/BorjaOuterelo/wikianywhere/commit/ca601d39f6e9ea45465a27fec6783200ee066668))
* **skills:** serve 13 of claude-obsidian's 15 skills ([5e9e551](https://github.com/BorjaOuterelo/wikianywhere/commit/5e9e55100a63d317e3638574a61d618cd68fc678))
* **vault:** add confined read access to shared folders ([235f163](https://github.com/BorjaOuterelo/wikianywhere/commit/235f163e99c4f69f339cdb777e40709d89dff295))


### Bug Fixes

* **auth:** close the database explicitly ([391ec3c](https://github.com/BorjaOuterelo/wikianywhere/commit/391ec3c2382dde46198c12d7546c77cb9bc73d6e))
* **auth:** limit request bodies and warn about local programs at sign-in ([cdf5f4d](https://github.com/BorjaOuterelo/wikianywhere/commit/cdf5f4dad5917ecab4e893a9781abd4c7bf75748))
* **skills:** match upstream's trust and trigger rules ([079db56](https://github.com/BorjaOuterelo/wikianywhere/commit/079db56b41f46ee89158fe0e6121c5d594a24f21))
* **vault:** accept a trailing slash when listing a folder ([984c589](https://github.com/BorjaOuterelo/wikianywhere/commit/984c58922060d603cd10f28aa4cfae44e038822b))


### Documentation

* add contributing, security and conduct policies ([88d0935](https://github.com/BorjaOuterelo/wikianywhere/commit/88d093588a04ef6922334bca08361a3a563537be))
* add design and architecture decision records ([75db480](https://github.com/BorjaOuterelo/wikianywhere/commit/75db480203094b6fb5549f0dd3647a18ff94cf24))
* add the user guide, threat model and maintenance guides ([ac003a0](https://github.com/BorjaOuterelo/wikianywhere/commit/ac003a0b1727de84c1788e575686e25dc3b483d3))
* draw how it works on the front page ([594bf3b](https://github.com/BorjaOuterelo/wikianywhere/commit/594bf3bea3d82d6f0779333f7eb5f9e269a7224f))
* explain how to use a Synology reverse proxy ([e9edf17](https://github.com/BorjaOuterelo/wikianywhere/commit/e9edf17a31a98e141d0b8ab3c05eeec1c2ce0c72))
* explain the MCP tools and the Skills extension ([692c52e](https://github.com/BorjaOuterelo/wikianywhere/commit/692c52eeefc3a60cf2f08d913abd8c07e0714eed))
* say that claude.ai has been tried ([ddfc3d3](https://github.com/BorjaOuterelo/wikianywhere/commit/ddfc3d3bd9a5c7dae9e87d0541f0c14a22e6b3aa))
* say that the phone app has been tried ([b26710f](https://github.com/BorjaOuterelo/wikianywhere/commit/b26710f37b75f501718e90e2fd6b9fa3ae2d17c7))
* say whose trademarks we mention ([c3541b7](https://github.com/BorjaOuterelo/wikianywhere/commit/c3541b70e988dbe6fb24bb3ab253c9088555040b))
* update the tested status ([4fbef1a](https://github.com/BorjaOuterelo/wikianywhere/commit/4fbef1a3dd83a91c68ddbf98d8e93c4d94b64f92))


### Code Refactoring

* **cli:** rename sign-out-all to disconnect-all ([d4f068a](https://github.com/BorjaOuterelo/wikianywhere/commit/d4f068aeaedb799385638daa0e8b28341122ae59))
* rename the project to wikianywhere ([2a63a33](https://github.com/BorjaOuterelo/wikianywhere/commit/2a63a33a9675ad282958e212eee9463b22390d4a))
