#!/usr/bin/env bash
# Verify the same installed module with two real UIDs and private preferences.
set -euo pipefail
[[ ${GALLERY_TEST_GUEST:-} == dedicated && $(uname -n) == gallery-lab && $UID == 1000 ]]
[[ $(systemd-detect-virt) == qemu && -r /etc/gallery-pacman.conf && ! -e /var/lib/pacman/db.lck ]]
[[ -f /usr/lib/sky-gallery/modules/extra.json && -f /usr/lib/sky-gallery/modules/raster.json ]]
first=$(mktemp -d --tmpdir="$HOME/runs" profile-XXXXXXXX)
export XDG_CONFIG_HOME="$first/config" XDG_STATE_HOME="$first/state"
python3 -IB - <<'PY'
import sys
sys.path.insert(0, "/usr/lib/sky-gallery")
from gallery import settings
from gallery.modules import Registry
settings.write({"formats": ["png", "qoi"]})
registry = Registry(settings.read())
registry.verify("extra")
registry.accepted("extra")
assert registry.state("extra") == "启用"
print("first-profile enabled", registry.inventory.installed["extra"])
PY
# A second numeric UID with no login, groups or persistent home. A systemd
# DynamicUser service has an additional syscall filter unlike a desktop user.
! getent passwd 61047 && ! getent group 61047 && ! pgrep -u 61047 > /dev/null || exit 1
sudo -n setpriv --reuid=61047 --regid=61047 --clear-groups --no-new-privs -- \
    env -i HOME=/nonexistent PATH=/usr/bin LANG=C.UTF-8 /usr/bin/python3 -IB - <<'PY'
import os
import sys
import tempfile
from pathlib import Path
assert os.getuid() == 61047 and not os.getgroups()
sys.path.insert(0, "/usr/lib/sky-gallery")
from gallery import settings
from gallery.modules import Registry
with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    os.environ["HOME"] = str(root)
    os.environ["XDG_CONFIG_HOME"] = str(root/"config")
    os.environ["XDG_STATE_HOME"] = str(root/"state")
    assert not settings.read()
    settings.write({"formats": ["png"]})
    registry = Registry(settings.read())
    registry.verify("raster")
    registry.verify("extra")
    assert registry.state("extra") == "已安装停用"
    assert registry.gate("image.qoi") == "SG-MODULE" and registry.gate("image.png") is None
    print("second-profile disabled", registry.inventory.installed["extra"])
PY
python3 -IB - <<'PY'
import sys
sys.path.insert(0, "/usr/lib/sky-gallery")
from gallery import settings
from gallery.modules import Registry
registry = Registry(settings.read())
assert registry.formats == {"png", "qoi"}
registry.verify("extra")
assert registry.gate("check.qoi") is None
print("first-profile unchanged", registry.inventory.installed["extra"])
PY
pacman -Qkk sky-gallery-extra sky-gallery-raster
