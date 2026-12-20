# 本次构建的依赖与许可核对

源码 `dd5230be2d186c8b9adbcae2f9f3dccf4991fb14`，Arch x86_64 版本 `0.1.0-31`。
项目许可尚未指定。LicenseRef-Undeclared 表示尚无发行授权。下表使用 Arch 软件仓的包声明，没有代替上游法律文本，也未授予再分发权。

直接依赖来自各包的 .PKGINFO。所有条目均以同批 .BUILDINFO 中的版本和配套 core 与 extra 数据库交叉核对。core 表示必需运行库，optional 表示系统可选依赖，build 和 check 表示构建或测试，backend 表示另核对的图形或解码后端。其余标识为可选包的短名。此表不等同于系统内所有传递依赖。

交付目录不捆绑这些第三方系统包。由本机 pacman 从可信且一致的来源安装。HEVC 等编码的专利与使用条件因地区而异。涉及 GPL、AGPL、LGPL、特殊许可或另行捆绑时，发行前须逐项核对版权声明、源码提供义务、链接方式和运行条件。测试签名材料及外部样本不随包提供。

| Arch 包 | 构建时版本 | 使用位置 | 许可声明 | 仓库 |
|---|---|---|---|---|
| acl | 2.4.0-1 | check | LGPL-2.1-or-later AND GPL-2.0-or-later | core |
| adwaita-icon-theme | 51.0-1 | core | CC-BY-SA-3.0 OR LGPL-3.0-only | extra |
| at-spi2-core | 2.62.2-1 | backend | LGPL-2.1-or-later | extra |
| bubblewrap | 0.13.1-1 | core | LGPL-2.1-or-later | extra |
| cairo | 1.18.6-1 | backend | LGPL-2.1-only OR MPL-1.1 | extra |
| ffmpeg | 2:9.1-4 | backend | GPL-3.0-only | extra |
| ffmpegthumbnailer | 2.4.2-1 | video | GPL-2.0-or-later | extra |
| fontconfig | 2:2.18.4-1 | check、editor | HPND AND Unicode-DFS-2016 | extra |
| ghostscript | 10.08.1-1 | design | AGPL-3.0-or-later | extra |
| glib2 | 2.90.2-1 | backend | LGPL-2.1-or-later | core |
| glibc | 2.44+r95+ga19add984c22-1 | core | GPL-2.0-or-later、LGPL-2.1-or-later | core |
| gnupg | 2.4.9-4 | core | BSD-2-Clause、BSD-3-Clause、BSD-4-Clause、CC0-1.0、GPL-2.0-or-later、GPL-3.0-or-later、LGPL-2.1-or-later、LGPL-3.0-or-later OR GPL-2.0-or-later、MIT、Unicode-TOU | core |
| gtk4 | 1:4.24.2-1 | core | LGPL-2.1-or-later | extra |
| imagemagick | 7.1.2.38-1 | design、hdr | ImageMagick | extra |
| lcms2 | 2.20-1 | backend | MIT | extra |
| libarchive | 3.8.11-2 | archives、check | BSD-2-Clause、BSD-4-Clause-UC、Apache-2.0 OR CC0-1.0 OR OpenSSL | core |
| libavif | 1.4.2-1 | modern | LicenseRef-libavif | extra |
| libgcc | 16.2.1+r23+gd564253eb6c8-1 | core | GPL-3.0-or-later WITH GCC-exception-3.1、GFDL-1.3-or-later | core |
| libheif | 1.23.7-2 | modern | LGPL-3.0-or-later | extra |
| libjpeg-turbo | 3.2.1-1 | backend | BSD-3-Clause、IJG | extra |
| libjxl | 0.13.0-1 | modern | BSD-3-Clause | extra |
| libpng | 1.6.59-1 | backend | libpng-2.0 | extra |
| libraw | 0.22.3-1 | raw | CDDL-1.0、LGPL-2.1-only | extra |
| librsvg | 2:2.63.5-1 | design | LGPL-2.1-or-later | extra |
| libtiff | 4.7.2-2 | backend | libtiff | extra |
| libvips | 8.19.0-1 | backend | LGPL-2.1-or-later | extra |
| libwebp | 1.6.0-2 | build、editor、modern、raster | BSD-3-Clause | extra |
| openexr | 3.5.5-1 | hdr | BSD-3-Clause | extra |
| openjpeg2 | 2.5.4-1 | extra | BSD-2-Clause、MIT | extra |
| pacman | 7.1.0.r9.g54d9411-4 | core | GPL-2.0-or-later | core |
| perl-image-exiftool | 13.68-1 | metadata | Artistic-1.0-Perl OR GPL-3.0-or-later | extra |
| polkit | 128-1 | optional | LGPL-2.0-or-later | extra |
| poppler | 26.12.0-1 | pages | GPL-2.0-only、GPL-3.0-or-later、LGPL-2.0-or-later、LGPL-2.1-or-later、MIT、HPND-sell-variant | extra |
| python | 3.14.10-1 | core | PSF-2.0 | core |
| python-cairo | 1.29.2-1 | core | LGPL2.1、MPL | extra |
| python-gobject | 3.58.2-1 | core | LGPL-2.1-or-later | extra |
| python-pillow | 13.0.0-1 | archives、build、design、editor、extra、hdr、library、metadata、modern、pages、raster、raw、video | MIT-CMU | extra |
| python-pyvips | 3.1.1-1 | build、pages、raster | MIT | extra |
| rust | 1:1.100.1-1 | build | Apache-2.0 OR MIT | extra |
| sqlite | 3.55.0-1 | check、library | LicenseRef-Sqlite | core |
| util-linux | 2.42.4-1 | core | BSD-2-Clause、BSD-3-Clause、BSD-4-Clause-UC、GPL-2.0-only、GPL-2.0-or-later、GPL-3.0-or-later、ISC、LGPL-2.1-or-later、LicenseRef-PublicDomain | core |
| zstd | 1.6.0-1 | backend | BSD-3-Clause、GPL-2.0-only | core |

## 校验信息

下列 SHA-256 用于核对文件。校验文件不能替代可信来源、系统签名和安装授权。本机交付目录的 BUILD.json 还记录了各系统依赖在仓库中的包摘要。

| 文件 | SHA-256 |
|---|---|
| core.db | `14324250d60351fb0d50f936704c28c8c146b51d7dfea3b7f9e8ae0767fc3448` |
| extra.db | `e9dd2a8fc5aa7139a7129cc09913ef63d00d5ea4ee28267afa7f945decebec81` |
| PKGBUILD | `8b525691b88b355ba3fe41155d7a9bd6d83e9e59d2462d93d9fa4caf37b07f23` |
| SHA256SUMS | `48c2358781386678bc5c8f1cfabfd89fb317b41fd7063e85e4eaea27ffd09942` |
| SOURCE_COMMIT | `16848734f326ed97e6d3ae9ebf944e4d31e287fd454b79373f842a2170f19404` |
| SOURCE_DATE_EPOCH | `3e4d2ccc36ea0b75683502998dfcb3ac987882cb450df2d35ea0aa199f416507` |
| sky-gallery-0.1.0.tar.gz | `c5cc28e0f4b9bdd93979bbc1150eceee0debe1f015ae240433b9f07b64255678` |
| sky-gallery-0.1.0-31-x86_64.pkg.tar.zst | `8483f82477029784f4379d95c2ec106c77329bbb8fee879c17a95f60becadb20` |
| sky-gallery-archives-0.1.0-31-x86_64.pkg.tar.zst | `3d7ab539250b8069a30c4917e5c7958024a076e9c0036438113f71cd615edb6d` |
| sky-gallery-design-0.1.0-31-x86_64.pkg.tar.zst | `dfb3709ecb3294e07f9b07f2cbb01094b8f9dc68509d25961c27273d4640916e` |
| sky-gallery-editor-0.1.0-31-x86_64.pkg.tar.zst | `c533388364b134f758cbadfe8f6b19fdd0e06a611004bff2f32f5b9ce5ad31ef` |
| sky-gallery-extra-0.1.0-31-x86_64.pkg.tar.zst | `780b8ecd78c4b1537322650c5fd9dcd61dc123ac0c3898a8e80181a9b39457ff` |
| sky-gallery-hdr-0.1.0-31-x86_64.pkg.tar.zst | `871824c906edbbd62948f5ea2eae8cd49941b4246e20e7ec431a1776d4a9d56e` |
| sky-gallery-library-0.1.0-31-x86_64.pkg.tar.zst | `d23deb8d047977cc2c81df1980a91c11ed8389a7dfce877e44fd3cb02d24aaf6` |
| sky-gallery-metadata-0.1.0-31-x86_64.pkg.tar.zst | `97fed07fc722b06c3a12ff105b87bca692aad11289b8d698eecd63ccf768a9ea` |
| sky-gallery-modern-0.1.0-31-x86_64.pkg.tar.zst | `b96d509b759491eb9af4706aeb253d1352262f5a07384bfa8f4b3929bc16739b` |
| sky-gallery-pages-0.1.0-31-x86_64.pkg.tar.zst | `e0da4be635449d60a98e0a76150dc92f45adea51b0e9a5106b723396ae2ea20f` |
| sky-gallery-raster-0.1.0-31-x86_64.pkg.tar.zst | `997fc54fd120fbccd782d058d11e247743af15d59c98d3844024d3bb92627f78` |
| sky-gallery-raw-0.1.0-31-x86_64.pkg.tar.zst | `46ad44963fd992d69b1cb1f7fcdd8fdb5d03e978f44748abe24cc9f866a6b715` |
| sky-gallery-video-0.1.0-31-x86_64.pkg.tar.zst | `9e5aa4598be8ba9b610c082ea501a0ae45bf95a23dbfafc11796a0f6635fda00` |
