# 本次构建的依赖与许可核对

源码 `3a7958f7d6492cefc5c1b309f8bc549c5b3a5324`，Arch x86_64 版本 `0.1.0-35`。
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
| PKGBUILD | `7872d9457e056420d68f5636e59ee46232faf61c40ac26acfc962c6b4f1316c1` |
| SHA256SUMS | `08bc8e99b0dfb031c73c20d09e6932aca075659f6f14c74d03851597d89832be` |
| SOURCE_COMMIT | `767789782cf88027b127376993704a3b3ec7fb76d277f3d2884d1732bd7b97e5` |
| SOURCE_DATE_EPOCH | `a5d6d295484d136e67847e80b573ff4a131e06abf8cbea1243a51dad3151b361` |
| sky-gallery-0.1.0.tar.gz | `71f8d71399241f670bab5257151d41f2cdb5073ca63a5d46ddea8d8fc500d71e` |
| sky-gallery-0.1.0-35-x86_64.pkg.tar.zst | `499120d94587115681bf90fb30e516f8a7df622c6412e61578e1621a3b7f5fd8` |
| sky-gallery-archives-0.1.0-35-x86_64.pkg.tar.zst | `6f1ca2c70eefbb5d87ef11e0117891e223167a0702093f7dc5cbe784c42f8936` |
| sky-gallery-design-0.1.0-35-x86_64.pkg.tar.zst | `c70c915e37d82954bfaf7820e7d480a2ab5f59e5f61ab015195f249ebf17b077` |
| sky-gallery-editor-0.1.0-35-x86_64.pkg.tar.zst | `678924eef897ff8f085f7acf9e6877c6556764a49c44a6d60539ad291cfb2b62` |
| sky-gallery-extra-0.1.0-35-x86_64.pkg.tar.zst | `e21fda9cf41e8dd6b8bf2f399a6ef62f1874479dfab716bc2029bde8da5f9641` |
| sky-gallery-hdr-0.1.0-35-x86_64.pkg.tar.zst | `dc094933b9c26e56316a554ebbd1f04488c517d4733024fca0aeba7f565f7618` |
| sky-gallery-library-0.1.0-35-x86_64.pkg.tar.zst | `6acc87a5695abbd7b852bd2d77550145958e4fab3846fb7cf83dd4fe39b8d66e` |
| sky-gallery-metadata-0.1.0-35-x86_64.pkg.tar.zst | `ad281b288d223541b521c6ad46b6b6834f35e4549113ad7901cf32fa8698e689` |
| sky-gallery-modern-0.1.0-35-x86_64.pkg.tar.zst | `600bf60ddc47759bf6904f42ef59a24effa296ce731c396e47743b071fc896f9` |
| sky-gallery-pages-0.1.0-35-x86_64.pkg.tar.zst | `d0fb0b40a13f3c52e0df38762bea05bc9f6342db694a3ee6e53f51f00431797a` |
| sky-gallery-raster-0.1.0-35-x86_64.pkg.tar.zst | `ee234fada39cdf62b6d55f7f16c6e86623c7420e716fd2f2932b3def42fe3295` |
| sky-gallery-raw-0.1.0-35-x86_64.pkg.tar.zst | `c9a6ea969437dfb7bad1a2bb54c0680d7c1d913586cfb78f67e7d935cb7d92d5` |
| sky-gallery-video-0.1.0-35-x86_64.pkg.tar.zst | `b9f9b0ce2b7c7be6a2624cfe6fd124250f97146d479ad23ba5c87de560cdcf96` |
