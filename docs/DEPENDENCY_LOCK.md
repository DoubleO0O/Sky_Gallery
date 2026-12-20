# 本次构建的依赖与许可核对

源码 `bcc9e2ae043ed958f610c7dcccb5fd8df130bb38`，Arch x86_64 版本 `0.1.0-34`。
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
| PKGBUILD | `021866d010cf57bc9bae14189ecba8dbaf0f5309fb356442d81eaeae7519c5bc` |
| SHA256SUMS | `da1c358329d1d3fa93536a61053b6553b70bfaa4c44a9c1803ab6bec166301a3` |
| SOURCE_COMMIT | `fcf93db4184accfcd809342f588fe5eafa34d24bc4cfb762b159ba840915def4` |
| SOURCE_DATE_EPOCH | `ed2c37920818cb684e4e10f689714996606ea8d0af9b8de4c0cc424fd8de0876` |
| sky-gallery-0.1.0.tar.gz | `7cdc76e39bae0c1c0da308b7e48b71175381455f2a6333a28f65f1486b23e040` |
| sky-gallery-0.1.0-34-x86_64.pkg.tar.zst | `7aa6771a87c4174024ed6ba97b4cb71074cd52614d5335248c73961e42bdffbc` |
| sky-gallery-archives-0.1.0-34-x86_64.pkg.tar.zst | `26248802149c63c5926f79818b90be6901230cf3ab625398f9b79e444daf08f3` |
| sky-gallery-design-0.1.0-34-x86_64.pkg.tar.zst | `d095bdd071fef16e70e392cdf0272622a9db65ce4679455417e011a1a29ea940` |
| sky-gallery-editor-0.1.0-34-x86_64.pkg.tar.zst | `e9b54aa19748e5a2df0a79d5f6d0315dba6bf28b4126e38f005c77e66b650141` |
| sky-gallery-extra-0.1.0-34-x86_64.pkg.tar.zst | `210607d9385c4e478d70fb5d182d014142ad5aaa0ac2a4f4d7114b6546d283a2` |
| sky-gallery-hdr-0.1.0-34-x86_64.pkg.tar.zst | `d852b1b241edda86bc311122042970130c8a27d073e5b087f6553dba11cd2608` |
| sky-gallery-library-0.1.0-34-x86_64.pkg.tar.zst | `a3ca9f818b5ea01de3c830edbc39bef84ecd6ed278738eda5f4ea6a9495818b8` |
| sky-gallery-metadata-0.1.0-34-x86_64.pkg.tar.zst | `e23bab344e822265f52841e9e2306a0991144f939bb7aa9053dd8b29473f66b3` |
| sky-gallery-modern-0.1.0-34-x86_64.pkg.tar.zst | `b166d9d99d11396e534928dd68bc576d9b1180b28eb031c79a3ee5c5bac9b628` |
| sky-gallery-pages-0.1.0-34-x86_64.pkg.tar.zst | `e745f690c703d965aa8cde5a94748f239d4d24ba9768fd520026feae0f9edd4b` |
| sky-gallery-raster-0.1.0-34-x86_64.pkg.tar.zst | `f523427ab6ed0fac214861c5bc6362f9f00c6fb90f400811a68744d49f838066` |
| sky-gallery-raw-0.1.0-34-x86_64.pkg.tar.zst | `3a8ee8635502f28c0439eca848e78d310971a1eb280feda050dadc1d5b86af3f` |
| sky-gallery-video-0.1.0-34-x86_64.pkg.tar.zst | `cb00fb81359f0abc7264c8c1dc636ddc1b6aba06fe8df2fc088047a59e2ebffe` |
