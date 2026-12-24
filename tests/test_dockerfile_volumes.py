"""Every named volume a container writes has its directory made and owned by the app user in
the image, so a new volume starts writable (a volume missing from the Dockerfile starts owned by
root: the manual volume of #269 did, and the monitor's first write failed with HTTP 500)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOUNT = re.compile(r"^\s+- ([a-z_]+):(/app/[a-z_]+)(:ro)?\s*(#.*)?$")


def writable_mounts() -> set[str]:
    found = set()
    for line in (ROOT / "compose.yaml").read_text().splitlines():
        m = MOUNT.match(line)
        if m and m.group(3) is None:
            found.add(m.group(2))
    return found


def owned_dirs() -> set[str]:
    text = (ROOT / "Dockerfile").read_text()
    chown = re.search(r"chown adl:adl ([^\n]+)", text)
    assert chown is not None, "the Dockerfile no longer chowns the app's directories"
    return set(chown.group(1).split())


def test_every_writable_volume_is_owned_by_the_app_user_in_the_image() -> None:
    mounts = writable_mounts()
    assert "/app/manual" in mounts  # the parser still sees the compose file's mounts
    missing = mounts - owned_dirs()
    assert not missing, f"add these to the Dockerfile's mkdir and chown: {sorted(missing)}"
