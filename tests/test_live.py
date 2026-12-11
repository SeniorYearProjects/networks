"""Layer 4: the submitted .pkt running inside the real Packet Tracer engine, driven over IPC (PTMP).

Needs Packet Tracer open and signed in, with the ExApp manifest registered:
    pytest -m live test_live.py
A copy of the submitted .pkt is opened; the original is never modified.
"""

import json
import re
import shutil
import socket
import time
import zipfile
from pathlib import Path

import pytest

from conftest import DIST, GROUP
from test_evidence import commands, sections
from test_spec import LINKS, PORTS, ROUTERS, SERVER_IPS, SWITCHES

pytestmark = pytest.mark.live
pytest.importorskip("packet_tracer_mcp")
from packet_tracer_mcp.backend import PacketTracer  # noqa: E402
from packet_tracer_mcp.config import ConnectionConfig  # noqa: E402
from packet_tracer_mcp.protocol import Wire, step  # noqa: E402

CREDS = Path.home() / ".config" / "cmps301-pt-tests" / "connection.json"
LIVE_DIR = Path(__file__).parent / ".live"
EXPECTED_DEVICES = set(ROUTERS + SWITCHES + [f"HQ-PC{i}" for i in range(1, 8)] + [f"BR-PC{i}" for i in range(1, 5)]
                       + ["DNS-WEB", "ADMIN-WEB", "INTERNET-SERVER"])

PC_VLAN = {}
ACCESS_HOSTS = {}
for _line in LINKS.splitlines():
    _d1, _p1, _d2, _p2 = _line.split()
    if _d1.startswith(("HQ-PC", "BR-PC")):
        PC_VLAN[_d1] = PORTS[_d2][_p2.replace("Fa", "FastEthernet")]
        ACCESS_HOSTS.setdefault(_d2, []).append((_d1, f"192.168.{PC_VLAN[_d1]}.1"))
    elif _d1 in SERVER_IPS and _d2 in SWITCHES:
        ACCESS_HOSTS.setdefault(_d2, []).append((_d1, SERVER_IPS[_d1][2]))

STATE = {"ips": {}, "outputs": {}}


def host_cmd(pt, device, command, timeout=90):
    with pt.session() as p:
        return pt._host_command(p, device, command, timeout)


def host_cmd_until(pt, device, command, pattern, timeout=60):
    """For commands like nslookup whose output arrives after Packet Tracer fires commandEnded."""
    with pt.session() as p:
        oid = p.device(device, "getCommandPrompt", "getObjectUuid")
        p.events.clear()
        p.subscribe(oid, "outputWritten", True)
        out = ""
        deadline = time.monotonic() + timeout
        try:
            p.device(device, "getCommandPrompt", step("enterCommand", (Wire.STRING, command)))
            while True:
                while p.events:
                    ev = p.events.popleft()
                    if ev.object_id == oid and ev.name == "outputWritten" and ev.args:
                        out += str(ev.args[0])
                if re.search(pattern, out) or time.monotonic() > deadline:
                    return out
                try:
                    p.receive_events(2)
                except socket.timeout:
                    pt._fast(p)
        finally:
            if p.sock is not None:
                p.sock.settimeout(p.config.timeout)
                p.subscribe(oid, "outputWritten", False)


def show(pt, device, command):
    out = pt.show(device, command)["output"]
    STATE["outputs"].setdefault(device, {})[command] = out
    return out


def ping(pt, device, dst):
    """Warm-up ping (ARP), then a measured ping. Returns (sent, received, output)."""
    host_cmd(pt, device, f"ping -n 2 {dst}")
    out = host_cmd(pt, device, f"ping {dst}")
    m = re.findall(r"Sent = (\d+), Received = (\d+)", out)
    assert m, f"unparseable ping output:\n{out}"
    sent, received = map(int, m[-1])
    return sent, received, out


def http_get(pt, device, url, timeout=45):
    proc = step("getProcess", (Wire.STRING, "HttpClient"))
    with pt.session() as p:
        before = p.device(device, proc, "getLastPageContent") or ""
        p.device(device, proc, step("go", (Wire.STRING, url)))
        deadline = time.monotonic() + timeout
        content = before
        while time.monotonic() < deadline:
            time.sleep(1)
            pt._fast(p)
            content = p.device(device, proc, "getLastPageContent") or ""
            if content != before:
                break
    return before, content


@pytest.fixture(scope="module")
def pt():
    if not CREDS.exists():
        pytest.skip("no ExApp credentials; see tests/README.md")
    cfg = json.loads(CREDS.read_text())
    pt = PacketTracer(ConnectionConfig(app_id=cfg["app_id"], secret=cfg["secret"], host=cfg.get("host", "127.0.0.1"),
                                       port=int(cfg.get("port", 39000)), timeout=60))
    status = pt.status()
    if not status.get("connected"):
        pytest.skip(f"Packet Tracer IPC not reachable: {status.get('problem')}")
    current = {d["name"] for d in pt.list_devices()}
    if current and not current <= EXPECTED_DEVICES | {"Power Distribution Device0", "Power Distribution Device1"}:
        pytest.skip("Packet Tracer has another project open; close it first so nothing unsaved is discarded")
    LIVE_DIR.mkdir(exist_ok=True)
    copy = LIVE_DIR / f"{GROUP}_live_copy.pkt"
    with zipfile.ZipFile(DIST / f"{GROUP}.zip") as zf:
        copy.write_bytes(zf.read(f"{GROUP}_EnterpriseNetwork.pkt"))
    pt.open_network(str(copy), discard_current=bool(current))
    for _ in range(20):
        out = pt.show("R-HQ2", "show ip ospf neighbor")["output"]
        if out.count("FULL") >= 2:
            break
        pt.fast_forward()
        time.sleep(2)
    for _ in range(3):
        pt.fast_forward()
    yield pt
    pt.close()


# --- convergence ---------------------------------------------------------------------

def test_live_version(pt):
    assert pt.status()["version"].startswith("9.0")


def test_live_ospf_converged(pt):
    out = show(pt, "R-HQ2", "show ip ospf neighbor")
    assert {"1.1.1.1", "3.3.3.3"} <= set(re.findall(r"^(\d+\.\d+\.\d+\.\d+)\s+\d+\s+FULL", out, flags=re.M))


# --- DHCP (also proves DHCP passes through the inbound ACLs on .20 and .70) ------------

@pytest.mark.parametrize("pc", sorted(PC_VLAN))
def test_live_dhcp_renew(pt, pc):
    host_cmd(pt, pc, "ipconfig /release", timeout=30)
    out = host_cmd(pt, pc, "ipconfig /renew", timeout=120)
    vlan = PC_VLAN[pc]
    ip = re.search(r"IP Address[ .]*: (\d+\.\d+\.\d+\.\d+)", out)
    assert ip, f"no lease:\n{out}"
    ip = ip.group(1)
    STATE["ips"][pc] = ip
    assert ip.startswith(f"192.168.{vlan}.") and int(ip.split(".")[-1]) >= 21, out
    assert re.search(rf"Default Gateway[ .]*: 192\.168\.{vlan}\.1\b", out), out
    assert re.search(r"DNS Server[ .]*: 192\.168\.50\.10\b", out), out


# --- connectivity matrix with real pings ------------------------------------------------

def _dst(name):
    return {"ADMIN": lambda: STATE["ips"]["HQ-PC1"], "ENGINEERING": lambda: STATE["ips"]["HQ-PC3"],
            "IT": lambda: STATE["ips"]["HQ-PC4"], "SERVER": lambda: "192.168.50.10",
            "ADMIN-WEB": lambda: "192.168.10.10", "INTERNET-SERVER": lambda: "198.51.100.10"}[name]()


PING_MATRIX = [
    (1, "HQ-PC1", "ENGINEERING", True), (2, "HQ-PC1", "IT", True), (3, "HQ-PC2", "SERVER", True),
    (4, "HQ-PC3", "ADMIN", True), (5, "HQ-PC5", "IT", True), (6, "HQ-PC3", "SERVER", True),
    (7, "HQ-PC4", "ADMIN", True), (8, "HQ-PC6", "ENGINEERING", True), (9, "HQ-PC7", "SERVER", True),
    (10, "BR-PC1", "ADMIN", True), (10, "BR-PC2", "ADMIN-WEB", True), (11, "BR-PC1", "SERVER", True),
    (12, "BR-PC3", "ADMIN", False), (12, "BR-PC4", "ADMIN-WEB", False), (13, "BR-PC3", "SERVER", True),
    (15, "BR-PC4", "INTERNET-SERVER", True), (16, "HQ-PC5", "ADMIN-WEB", True),
]


@pytest.mark.parametrize("n,pc,dst,expect", PING_MATRIX, ids=[f"T{n}-{pc}->{d}" for n, pc, d, _ in PING_MATRIX])
def test_live_ping(pt, n, pc, dst, expect):
    sent, received, out = ping(pt, pc, _dst(dst))
    if expect:
        assert received == sent, out
    else:
        assert received == 0, out


# --- DNS -------------------------------------------------------------------------------

DNS = [("BR-PC3", "www.cmps301.local", "192.168.50.10"), ("BR-PC4", "dns.cmps301.local", "192.168.50.10"),
       ("BR-PC3", "www.admin.local", "192.168.10.10"), ("HQ-PC1", "www.cmps301.local", "192.168.50.10"),
       ("BR-PC1", "www.admin.local", "192.168.10.10"), ("HQ-PC6", "dns.cmps301.local", "192.168.50.10")]


@pytest.mark.parametrize("pc,name,ip", DNS)
def test_live_nslookup(pt, pc, name, ip):
    answer = rf"Name:\s+{re.escape(name)}\s+Address:\s+(\S+)\s"
    out = host_cmd_until(pt, pc, f"nslookup {name}", rf"(?i){answer}|can't find|timed out")
    m = re.search(answer, out, flags=re.I)
    assert m and m.group(1) == ip, out


# --- HTTP through each PC's own browser (DNS + TCP 80 + ACLs + NAT) ----------------------

HTTP = [
    (3, "HQ-PC1", "http://www.cmps301.local", "Internal Network Web Portal", True),
    (6, "HQ-PC3", "http://www.cmps301.local", "Internal Network Web Portal", True),
    (9, "HQ-PC4", "http://www.cmps301.local", "Internal Network Web Portal", True),
    (10, "BR-PC1", "http://www.admin.local", "CMPS301 Administration Web Server", True),
    (11, "BR-PC2", "http://www.cmps301.local", "Internal Network Web Portal", True),
    (13, "BR-PC3", "http://www.cmps301.local", "Internal Network Web Portal", True),
    (15, "BR-PC3", "http://198.51.100.10", "CMPS301 External Internet Server", True),
    (15, "HQ-PC1", "http://198.51.100.10", "CMPS301 External Internet Server", True),
    (12, "BR-PC4", "http://www.admin.local", "CMPS301 Administration Web Server", False),
    (16, "HQ-PC3", "http://www.admin.local", "CMPS301 Administration Web Server", False),
    (16, "HQ-PC5", "http://192.168.10.10", "CMPS301 Administration Web Server", False),
]


@pytest.mark.parametrize("n,pc,url,text,expect", HTTP, ids=[f"T{n}-{pc}-{u.split('//')[1]}" for n, pc, u, _, _ in HTTP])
def test_live_http(pt, n, pc, url, text, expect):
    before, content = http_get(pt, pc, url, timeout=45 if expect else 60)
    assert text not in before, "stale page from an earlier test; reorder the cases"
    plain = " ".join(re.sub(r"<[^>]+>", " ", content).split())
    assert (text in plain) == expect, plain[:300]


# --- state the TA will inspect -------------------------------------------------------------

def test_live_nat_translations(pt):
    out = show(pt, "R-HQ2", "show ip nat translations")
    assert re.search(r"203\.0\.113\.2:\d+\s+192\.168\.\d+\.\d+:\d+\s+198\.51\.100\.10", out), out
    show(pt, "R-HQ2", "show ip nat statistics")


@pytest.mark.parametrize("router,needles", [
    ("R-BR1", ["eq bootps", "deny ip 192.168.70.0", "eq www", "permit ip 192.168.70.0"]),
    ("R-HQ1", ["eq bootps", "deny tcp 192.168.20.0", "permit ip 192.168.20.0 0.0.0.255 192.168.10.0"]),
])
def test_live_acl_counters(pt, router, needles):
    out = show(pt, router, "show access-lists")
    for needle in needles:
        line = next(ln for ln in out.splitlines() if needle in ln)
        assert "match" in line, f"{router}: '{line.strip()}' never matched"


@pytest.mark.parametrize("sw", SWITCHES)
def test_live_mac_table_learns_hosts_on_access_ports(pt, sw):
    """Entries age out (300 s, and the harness fast-forwards time), so every host talks right before the read."""
    for host, gateway in ACCESS_HOSTS[sw]:
        host_cmd(pt, host, f"ping -n 1 {gateway}")
    out = show(pt, sw, "show mac address-table dynamic")
    learned = {(int(v), p) for v, _, p in re.findall(r"^\s*(\d+)\s+([0-9a-f.]{14})\s+DYNAMIC\s+(\S+)", out, flags=re.M)}
    for port, vlan in PORTS[sw].items():
        if vlan != "trunk":
            short = port.replace("FastEthernet", "Fa")
            assert (vlan, short) in learned, f"{sw}: nothing learned on {short} VLAN {vlan}\n{out}"


# --- the live network matches the submitted evidence ------------------------------------

EVIDENCE_COMMANDS = {
    "R-HQ1": ["show ip interface brief", "show ip route", "show ip ospf neighbor", "show ip protocols",
              "show ip dhcp binding", "show access-lists", "show running-config"],
    "R-HQ2": ["show ip interface brief", "show ip route", "show ip ospf neighbor", "show ip protocols",
              "show ip dhcp binding", "show ip nat translations", "show ip nat statistics", "show access-lists",
              "show running-config"],
    "R-BR1": ["show ip interface brief", "show ip route", "show ip ospf neighbor", "show ip protocols",
              "show ip dhcp binding", "show access-lists", "show running-config"],
    "R-ISP": ["show ip interface brief", "show ip route", "show ip ospf neighbor", "show ip protocols",
              "show ip dhcp binding", "show access-lists", "show running-config"],
    **{s: ["show vlan brief", "show interfaces trunk", "show ip interface brief", "show mac address-table dynamic",
           "show cdp neighbors", "show running-config"] for s in SWITCHES},
}


def _stable(cmd, text):
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    if cmd == "show running-config":
        start = next(i for i, ln in enumerate(lines) if ln.startswith("Current configuration"))
        return lines[start + 1:]
    if cmd == "show ip route":
        return sorted(re.sub(r", \d\d:\d\d:\d\d,", ",", ln) for ln in lines)
    if cmd == "show ip ospf neighbor":
        return sorted(re.sub(r"\s+\d\d:\d\d:\d\d\s+", " ", ln) for ln in lines)
    return lines


@pytest.mark.parametrize("dev,cmd", [(d, c) for d in ROUTERS + SWITCHES for c in
                                     ["show running-config", "show ip interface brief", "show ip route",
                                      "show ip ospf neighbor", "show vlan brief", "show interfaces trunk"]
                                     if c in EVIDENCE_COMMANDS[d]])
def test_live_output_matches_submitted_evidence(pt, evidence, dev, cmd):
    submitted = commands(dev, sections(evidence)[dev]).get(cmd)
    if submitted is None:
        pytest.skip("not in submitted evidence")
    live = show(pt, dev, cmd)
    assert _stable(cmd, live) == _stable(cmd, submitted)


def test_live_write_fresh_evidence(pt):
    """Writes real outputs from this run in the assignment's evidence layout, for the group to review."""
    bar = "=" * 50
    parts = []
    for dev in ROUTERS + SWITCHES:
        parts += [bar, dev, bar]
        for cmd in EVIDENCE_COMMANDS[dev]:
            out = STATE["outputs"].get(dev, {}).get(cmd) or show(pt, dev, cmd)
            parts += [f"{dev}#{cmd}", out.rstrip(), ""]
    path = LIVE_DIR / f"{GROUP}_CommandEvidence.live.txt"
    path.write_text("\n".join(parts) + "\n")
    assert path.stat().st_size > 10000
