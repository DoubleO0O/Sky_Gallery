# 本次构建的依赖与许可核对

源码 `252edb5de419774c2f6143f6808c6fd0170ad785`，Arch x86_64 版本 `0.1.0-25`。
项目许可尚未指定。LicenseRef-Undeclared 表示尚无发行授权。下表使用 Arch 软件仓的包声明，没有代替上游法律文本，也未授予再分发权。

直接依赖来自各包的 .PKGINFO。所有条目均以同批 .BUILDINFO 中的版本和配套 core 与 extra 数据库交叉核对。core 表示必需运行库，optional 表示系统可选依赖，build 和 check 表示构建或测试，backend 表示另核对的图形或解码后端。其余标识为可选包的短名。此表不等同于系统内所有传递依赖。

交付目录不捆绑这些第三方系统包。由本机 pacman 从可信且一致的来源安装。HEVC 等编码的专利与使用条件因地区而异。涉及 GPL、AGPL、LGPL、特殊许可或另行捆绑时，发行前须逐项核对版权声明、源码提供义务、链接方式和运行条件。测试签名材料及外部样本不随包提供。

| Arch 包 | 构建时版本 | 使用位置 | 许可声明 | 仓库 |
|---|---|---|---|---|
| adwaita-icon-theme | 51.0-1 | core | CC-BY-SA-3.0 OR LGPL-3.0-only | extra |
| at-spi2-core | 2.62.2-1 | backend | LGPL-2.1-or-later | extra |
| bubblewrap | 0.13.1-1 | core | LGPL-2.1-or-later | extra |
| cairo | 1.18.6-1 | backend | LGPL-2.1-only OR MPL-1.1 | extra |
| ffmpeg | 2:9.1-4 | backend | GPL-3.0-only | extra |
| ffmpegthumbnailer | 2.4.2-1 | video | GPL-2.0-or-later | extra |
| fontconfig | 2:2.18.4-1 | editor | HPND AND Unicode-DFS-2016 | extra |
| ghostscript | 10.08.1-1 | design | AGPL-3.0-or-later | extra |
| glib2 | 2.90.2-1 | backend | LGPL-2.1-or-later | core |
| glibc | 2.44+r95+ga19add984c22-1 | core | GPL-2.0-or-later、LGPL-2.1-or-later | core |
| gnupg | 2.4.9-4 | core | BSD-2-Clause、BSD-3-Clause、BSD-4-Clause、CC0-1.0、GPL-2.0-or-later、GPL-3.0-or-later、LGPL-2.1-or-later、LGPL-3.0-or-later OR GPL-2.0-or-later、MIT、Unicode-TOU | core |
| gtk4 | 1:4.24.2-1 | core | LGPL-2.1-or-later | extra |
| imagemagick | 7.1.2.38-1 | design、hdr | ImageMagick | extra |
| lcms2 | 2.20-1 | backend | MIT | extra |
| libarchive | 3.8.11-2 | archives | BSD-2-Clause、BSD-4-Clause-UC、Apache-2.0 OR CC0-1.0 OR OpenSSL | core |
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
| sqlite | 3.55.0-1 | library | LicenseRef-Sqlite | core |
| util-linux | 2.42.4-1 | core | BSD-2-Clause、BSD-3-Clause、BSD-4-Clause-UC、GPL-2.0-only、GPL-2.0-or-later、GPL-3.0-or-later、ISC、LGPL-2.1-or-later、LicenseRef-PublicDomain | core |
| zstd | 1.6.0-1 | backend | BSD-3-Clause、GPL-2.0-only | core |

## 校验信息

下列 SHA-256 用于核对文件。校验文件不能替代可信来源、系统签名和安装授权。本机交付目录的 BUILD.json 还记录了各系统依赖在仓库中的包摘要。

| 文件 | SHA-256 |
|---|---|
| core.db | `14324250d60351fb0d50f936704c28c8c146b51d7dfea3b7f9e8ae0767fc3448` |
| extra.db | `e9dd2a8fc5aa7139a7129cc09913ef63d00d5ea4ee28267afa7f945decebec81` |
| PKGBUILD | `b7bd0c605eadc3422011df4407d8fa882d976dca5481a6fd6565160d2bd3eda8` |
| SHA256SUMS | `19452ec134a8d4f458b30d7ffa2edfb47f9ca4e409d3db2921415e4891985db0` |
| SOURCE_COMMIT | `9e74032d4f429ff9a760947a11fce80c6efbf138ec1f1696cae559fe2ac3946f` |
| SOURCE_DATE_EPOCH | `0c4c8f626467420e344d38935a00b392445eb1aa9149208421de77cae4175523` |
| sky-gallery-0.1.0.tar.gz | `e24209cb730f759b7d1bde6caad105935a63b1f8315d91391edc9201561b3652` |
| sky-gallery-0.1.0-25-x86_64.pkg.tar.zst | `d77c1744b3b457ff5c6c7f5d060756f92b5418165f43ca1c246abb74d64bcfbf` |
| sky-gallery-archives-0.1.0-25-x86_64.pkg.tar.zst | `b2c3aa552be034a9524ee9a8510596ac63e1c78f3e0f91b9592ff452d1585517` |
| sky-gallery-design-0.1.0-25-x86_64.pkg.tar.zst | `785e6ccccdf05b002fd95aaa92ec803fd61f427931cb420e603355f1c1c7e2ec` |
| sky-gallery-editor-0.1.0-25-x86_64.pkg.tar.zst | `d62a030b4bdbcd6fe2bd44e22442e7154dba3cc2dabc820a36b0f5bcad090d96` |
| sky-gallery-extra-0.1.0-25-x86_64.pkg.tar.zst | `e569d1f5941577a4ef30e4affa3e43b74bc0f059ea3540150cee13c48cb78ad5` |
| sky-gallery-hdr-0.1.0-25-x86_64.pkg.tar.zst | `8f0c9c3c2970522926ac7cc473027d87c7670e1c08b2dbb6eecbf5912a0869ee` |
| sky-gallery-library-0.1.0-25-x86_64.pkg.tar.zst | `73a1a6bbae8a0f34e940204ace729bb06d48d6934e60926c239b73a8e401cef2` |
| sky-gallery-metadata-0.1.0-25-x86_64.pkg.tar.zst | `d2c53d7dfba4975f9e3c660368e5a493a70581829a293fbc183be4da7fb58a68` |
| sky-gallery-modern-0.1.0-25-x86_64.pkg.tar.zst | `b279500b3bf137e90c4d341d8977350ab0b03e7bfcf6e65a40b8d6e64703031f` |
| sky-gallery-pages-0.1.0-25-x86_64.pkg.tar.zst | `c4ccddebf138c6db7039b3d645babb48459bdb8739c55d41ff670a8cef9abe92` |
| sky-gallery-raster-0.1.0-25-x86_64.pkg.tar.zst | `0a95d014489079fc36f04991c7731ddd3e5ac654e15207971a756131fc5cae5b` |
| sky-gallery-raw-0.1.0-25-x86_64.pkg.tar.zst | `f42a0dd36dfd18a27b5ccf84bd65b80e8b1c5239cef94cea9bea2daa6b1612d7` |
| sky-gallery-video-0.1.0-25-x86_64.pkg.tar.zst | `2b0c800189cff26b5530d817c516923b6647246ce8ec761a9ab3f39aa2a86c1f` |
