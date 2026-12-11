import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from ptfile import PktFile  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FINAL_PKT = Path(os.environ.get("PKT", ROOT / "security" / "EnterpriseNetwork_Part4.pkt"))
DIST = ROOT / "security" / "dist"
GROUP = "Group06"


@pytest.fixture(scope="session")
def pkt():
    return PktFile(FINAL_PKT)


@pytest.fixture(scope="session")
def zip_path():
    return DIST / f"{GROUP}.zip"


@pytest.fixture(scope="session")
def zip_members(zip_path, tmp_path_factory):
    out = tmp_path_factory.mktemp("zip")
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(out)
        names = zf.namelist()
    return out, names


@pytest.fixture(scope="session")
def submitted_pkt(zip_members):
    out, _ = zip_members
    return PktFile(out / f"{GROUP}_EnterpriseNetwork.pkt")


@pytest.fixture(scope="session")
def evidence(zip_members):
    out, _ = zip_members
    return (out / f"{GROUP}_CommandEvidence.txt").read_text(encoding="utf-8").replace("\r\n", "\n")


@pytest.fixture(scope="session")
def pdf_text(zip_members):
    out, _ = zip_members
    pdf = out / f"{GROUP}_Documentation.pdf"
    return subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
