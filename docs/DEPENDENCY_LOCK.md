# 本次构建的依赖与许可核对

源码 `e4bca66c6e1a6e159303ad2c7eb56bf4ff9ae727`，Arch x86_64 版本 `0.1.0-32`。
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
| PKGBUILD | `1aa843d093831085a82624bca51a07d4c2320d5ce8e2f68037cf267bd929a871` |
| SHA256SUMS | `2da9f83b84d91d3921358d0349312e486cbf8389917c18eca095801227ec9dd0` |
| SOURCE_COMMIT | `7bf59f442c6ae584e9494bdad4b8dab85d6df6d74689712efb934978cabb67b6` |
| SOURCE_DATE_EPOCH | `032622c737175027a12b63d16058052e236ebaf316f65cc1a491492f485a5eff` |
| sky-gallery-0.1.0.tar.gz | `b4a7dc46485aae0ada7e55eb9ec0001a632fc54dceeb0dcf94b20f234fe2e6df` |
| sky-gallery-0.1.0-32-x86_64.pkg.tar.zst | `c8ad38820959d8e3bf22671be736907115b9b89d5aafcd40ecb8f9746a4d8a27` |
| sky-gallery-archives-0.1.0-32-x86_64.pkg.tar.zst | `dcc88bf38bd2b38b74582adc3bdd4056e1bfe88ddd99ded9e20eb30dd833caff` |
| sky-gallery-design-0.1.0-32-x86_64.pkg.tar.zst | `2d37c77d6aea5446e13299ed879f174055d5e771c26eed49259a87b3688eab8a` |
| sky-gallery-editor-0.1.0-32-x86_64.pkg.tar.zst | `0df67c987330ecc2d3f49c687248532fdf99e70266079697f3f958c765e482fe` |
| sky-gallery-extra-0.1.0-32-x86_64.pkg.tar.zst | `d71f22a4b45f5d900ed90b842724cfe7c36d7685c779dcb8c758dfcc5e649648` |
| sky-gallery-hdr-0.1.0-32-x86_64.pkg.tar.zst | `a7a49f90029f047768822f7c3b3ba9b50b5f299771cd0ee86aad67587480d9b8` |
| sky-gallery-library-0.1.0-32-x86_64.pkg.tar.zst | `52148dbc9a2df7c748e78a70247c3dd693730c2345bb4607bfb8320c156cbe00` |
| sky-gallery-metadata-0.1.0-32-x86_64.pkg.tar.zst | `a44ba778ede1cc912686b867fb369f4e1862625b0a7ebc1a1b880f143837df27` |
| sky-gallery-modern-0.1.0-32-x86_64.pkg.tar.zst | `2e63d4228d940a36ebfe1417375742f8dc4af1cd3c67e734916ca7adefeb0f21` |
| sky-gallery-pages-0.1.0-32-x86_64.pkg.tar.zst | `ec3d769489ed51f5934ecb61685284e93724f41c5242fd55342af4b29c95b67c` |
| sky-gallery-raster-0.1.0-32-x86_64.pkg.tar.zst | `407f32549c88b127a19b6fb1f7e10f842276877495a0b77804d44cf21d544583` |
| sky-gallery-raw-0.1.0-32-x86_64.pkg.tar.zst | `4b5359fee53123f4420a878b9154527751e508278d7ec25a98fc58550902ef6b` |
| sky-gallery-video-0.1.0-32-x86_64.pkg.tar.zst | `f50d7207efff85b78189632b74e7ab0eb8de861417a63b5c03f473150f5ac78e` |
