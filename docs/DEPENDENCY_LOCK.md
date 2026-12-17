# 本次构建的依赖与许可核对

源码 `1645ff97d285bb7708308683bb047a3e6cf1894f`，Arch x86_64 版本 `0.1.0-26`。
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
| PKGBUILD | `7f0b82783cb5cc14ec304aedc1d40bd2823eaf6321b6f6c94df0a8896cb72a11` |
| SHA256SUMS | `8f2e5592c22444b42c7a06c2420792853f8a1ffbf204d862296b3abde45eda3b` |
| SOURCE_COMMIT | `b5437af534364b74d306e5a14344296077841c9de994f2884c9d1667a1951d98` |
| SOURCE_DATE_EPOCH | `e72c73fca926196122026ff0e17a33ec023063f03063474b0ab42c472a27f856` |
| sky-gallery-0.1.0.tar.gz | `60adce806ab5f1188fe1c8a3acf71ee7755d8b4856d4d04c188ca5890394f191` |
| sky-gallery-0.1.0-26-x86_64.pkg.tar.zst | `f5f26e3a7d572fb26720c4abc235911e9f84f32ce62fb5b9f6bee08d7a136784` |
| sky-gallery-archives-0.1.0-26-x86_64.pkg.tar.zst | `d222f5e4576cc4fa5ef6d0006240508d0bbb165ab173b6a31c40c67d848497d1` |
| sky-gallery-design-0.1.0-26-x86_64.pkg.tar.zst | `6ad1bf4f0d3e9076c930f68569712f547dfef3f62ece71ecef624a635cabc203` |
| sky-gallery-editor-0.1.0-26-x86_64.pkg.tar.zst | `1720d9e1fce036438333741f0cfb3fa9c4da66c5941ce8aa333cb727802a36ac` |
| sky-gallery-extra-0.1.0-26-x86_64.pkg.tar.zst | `1649f45561adfe333fd18a56cc53e551f1d26682cc687aa7646cdac0fcf95b57` |
| sky-gallery-hdr-0.1.0-26-x86_64.pkg.tar.zst | `8ee33c5125507185ebbeb8dd5f4bf8962561df851439508f3c2601d73b729062` |
| sky-gallery-library-0.1.0-26-x86_64.pkg.tar.zst | `6b8897b051ca298280919ad30dfa66ad82124e90ff796f0d97c527c8031b4cc6` |
| sky-gallery-metadata-0.1.0-26-x86_64.pkg.tar.zst | `d7d40076eb05b4d9ed57c2c72493adddb7a075143aec3e332495c5b8830b7046` |
| sky-gallery-modern-0.1.0-26-x86_64.pkg.tar.zst | `90a217eaa8cf3a0f0c1e8fd4039f499b7285b10c47523d323ddfe7ed8f8a3831` |
| sky-gallery-pages-0.1.0-26-x86_64.pkg.tar.zst | `349c82a6950ecaf63e7c943b6d9bdc482534ed1aefb959c606656d08d12a8a6e` |
| sky-gallery-raster-0.1.0-26-x86_64.pkg.tar.zst | `864822f6e1119e1c6deeee065cb46212c2fd597410b34039c8da3c638f29c40f` |
| sky-gallery-raw-0.1.0-26-x86_64.pkg.tar.zst | `89ad3684a6fdc02f56fa30bbb3ea07460892a9c965939f0107a467449f00801d` |
| sky-gallery-video-0.1.0-26-x86_64.pkg.tar.zst | `c51b468f62e26ea7a116137ba1dd34cfdcd001352160d65e486e3e82d99a3692` |
