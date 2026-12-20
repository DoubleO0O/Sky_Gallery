# 本次构建的依赖与许可核对

源码 `26441da57d6aa5957411b754925b817b222c7d0c`，Arch x86_64 版本 `0.1.0-33`。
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
| PKGBUILD | `e74891e08ccd8cdef0200512689c500cd5b77659ef47a31a088135293837b38c` |
| SHA256SUMS | `0fe0092df53d75be5adf87c694bb655131ae8c6caf51f9a759f5abc7646db87d` |
| SOURCE_COMMIT | `70b570bbaee4e6c22b3f63eb26c240f2c970eb57cd3ff5563263dcd19b89620a` |
| SOURCE_DATE_EPOCH | `d14cd4f9f72fef6938e45211d55492b9231bb120693b97670350f713bda1bef4` |
| sky-gallery-0.1.0.tar.gz | `1ece1b1284bdae5cb78a5bd4b9557eb89079a0be25ba08978c7dc6346fbd5070` |
| sky-gallery-0.1.0-33-x86_64.pkg.tar.zst | `0477f9a2bec57078a3d42834b2d15123c1e5383d21908a7359b2f1a48cedb99e` |
| sky-gallery-archives-0.1.0-33-x86_64.pkg.tar.zst | `3927cfa6f1731665453f28c1e2adfe5fcbf470d737a8496a8277006639a53048` |
| sky-gallery-design-0.1.0-33-x86_64.pkg.tar.zst | `88d27637455f3f9a0ae700cfb28bea96461c43ec9a07c61e06aacf89180f7ad9` |
| sky-gallery-editor-0.1.0-33-x86_64.pkg.tar.zst | `7786291ee851478272a0b0064550462c7c69237c47955e55a2358a5c42ff5619` |
| sky-gallery-extra-0.1.0-33-x86_64.pkg.tar.zst | `156a91d8c38a3d52f02d26b0d73ae4ed81f79ff387f2061c9522f5f96b978d86` |
| sky-gallery-hdr-0.1.0-33-x86_64.pkg.tar.zst | `033ec391e9ac677db76d0facdd0891ed1412803e4db39eee3da15affd6fcc5ea` |
| sky-gallery-library-0.1.0-33-x86_64.pkg.tar.zst | `9337bbbe556e863c8f057f5805744ddf21d1d6fde6815523cc93a9ad0f4868c5` |
| sky-gallery-metadata-0.1.0-33-x86_64.pkg.tar.zst | `8f6b3f663ae3be7381507ddce784738a0dd43035dead95777733c9026bcd02fd` |
| sky-gallery-modern-0.1.0-33-x86_64.pkg.tar.zst | `cffaff24dfb3f8504a7d89bae208d2ee69ea5d55cc8978d1342b3f5dc3d45242` |
| sky-gallery-pages-0.1.0-33-x86_64.pkg.tar.zst | `109023f08c8ea418d63786f5ecc9be3facfa61cb2b0db765abccf5e2bbd977f8` |
| sky-gallery-raster-0.1.0-33-x86_64.pkg.tar.zst | `ecaaad90d249b6823666856b622ef837a5d434bb052ab062f613f365f1092a50` |
| sky-gallery-raw-0.1.0-33-x86_64.pkg.tar.zst | `f271acb516a02a5ceebf3a636c0ed96a4c6066e1384a9cf93306a8e364c0c486` |
| sky-gallery-video-0.1.0-33-x86_64.pkg.tar.zst | `2d864a0531431ade512ea2f50f373e31d029c07257dd8aee22cdb5d439f6591b` |
