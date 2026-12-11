"""Layer 2: the submission bundle, and whether the command evidence really comes from the submitted .pkt.

Tests marked `advisory` flag weaknesses a TA could question; they are not hard requirements in the PDF.
"""

import re

import pytest

from conftest import GROUP
from ptfile import in_net, interfaces, norm_mac, short_port
from test_spec import LINKS, PCS, PORTS, ROUTERS, SWITCHES

advisory = pytest.mark.advisory

PDF_SECTIONS = ["Group Members", "Network Diagram", "Device List", "IP Addressing Table", "VLAN Table",
                "Router Interface Table", "Routing Summary", "DHCP Summary", "DNS Summary", "HTTP Summary",
                "NAT/PAT Summary", "ACL Summary", "Connectivity Results", "Troubleshooting Results"]

MATRIX_EXPECTED = [("ADMIN", "ENGINEERING", "PASS"), ("ADMIN", "IT", "PASS"), ("ADMIN", "SERVER", "PASS"),
                   ("ENGINEERING", "ADMIN", "PASS"), ("ENGINEERING", "IT", "PASS"),
                   ("ENGINEERING", "SERVER", "PASS"), ("IT", "ADMIN", "PASS"), ("IT", "ENGINEERING", "PASS"),
                   ("IT", "SERVER", "PASS"), ("BRANCH-STAFF", "ADMIN", "PASS"), ("BRANCH-STAFF", "SERVER", "PASS"),
                   ("BRANCH-STUDENTS", "ADMIN", "FAIL"), ("BRANCH-STUDENTS", "SERVER", "PASS"),
                   ("BRANCH-STUDENTS", "DNS", "PASS"), ("BRANCH-STUDENTS", "INTERNET-SERVER", "PASS"),
                   ("ENGINEERING", "ADMIN using HTTP", "FAIL")]


# --- evidence parsing ---------------------------------------------------------------

def sections(text):
    parts = re.split(r"^=+\n([A-Z0-9-]+)\n=+\n", text, flags=re.M)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}


def commands(device, body):
    out, cur = {}, None
    for line in body.splitlines():
        m = re.match(rf"^{re.escape(device)}[#>](.*)$", line)
        if m:
            cmd = m.group(1).strip()
            cur = cmd if cmd.startswith("show") else None
            if cur:
                out[cur] = []
            continue
        if cur is not None:
            out[cur].append(line)
    return {k: "\n".join(v) for k, v in out.items()}


@pytest.fixture(scope="module")
def ev(evidence):
    return {dev: commands(dev, body) for dev, body in sections(evidence).items()}


def cli_port(p):
    p = re.sub(r"^(Gig|Gi|Gig )\s*", "G", p.strip())
    return re.sub(r"^(Fas|Fa|Fas )\s*", "Fa", p)


# --- bundle ---------------------------------------------------------------------------

def test_zip_contains_exactly_three_named_files(zip_members):
    _, names = zip_members
    assert sorted(names) == sorted([f"{GROUP}_EnterpriseNetwork.pkt", f"{GROUP}_Documentation.pdf",
                                    f"{GROUP}_CommandEvidence.txt"])


def test_submitted_pkt_matches_final_project(pkt, submitted_pkt):
    for name, d in pkt.devices.items():
        s = submitted_pkt.devices[name]
        assert (s.running, s.startup) == (d.running, d.startup), name
        if d.server:
            assert s.server == d.server, name
        if d.nic:
            assert s.nic.dhcp == d.nic.dhcp, name
    assert submitted_pkt.links == pkt.links


def test_submitted_pkt_opens_in_required_version(submitted_pkt):
    assert submitted_pkt.version.startswith("9.0")


# --- documentation PDF ----------------------------------------------------------------

def test_pdf_has_all_14_sections_in_order(pdf_text):
    pos = -1
    for i, title in enumerate(PDF_SECTIONS, 1):
        m = re.search(rf"^\s*{i}\.\s+{re.escape(title)}\s*$", pdf_text, flags=re.M | re.I)
        assert m, f"section {i}. {title} missing"
        assert m.start() > pos, f"section {i} out of order"
        pos = m.start()


def test_pdf_acl_text_matches_pkt(pkt, pdf_text):
    flat = " ".join(pdf_text.split())
    for router in ("R-BR1", "R-HQ1"):
        for ln in pkt.devices[router].running:
            if ln.startswith((" permit", " deny")) or ln.startswith("ip access-list extended"):
                assert " ".join(ln.split()) in flat, f"{router}: {ln.strip()!r} not in PDF"


def test_pdf_connectivity_results_cover_matrix(pdf_text):
    rows = re.findall(r"^\s*(\d{1,2})\s{2,}(.+)$", pdf_text.split("13. Connectivity Results")[1]
                      .split("14. Troubleshooting")[0], flags=re.M)
    numbers = sorted({int(n) for n, _ in rows if 1 <= int(n) <= 16})
    assert numbers == list(range(1, 17))


def test_pdf_lists_all_members(pdf_text):
    section = pdf_text.split("2. Network Diagram")[0]
    names = re.findall(r"^\s*[1-4]\s{2,}(\S+ \S+)", section, flags=re.M)
    assert len(names) == 4, names


# --- evidence structure and hygiene ---------------------------------------------------

REQUIRED = {
    "R-HQ1": ["show ip interface brief", "show ip route", "show ip ospf neighbor", "show ip protocols",
              "show ip dhcp binding", "show access-lists", "show running-config"],
    "R-HQ2": ["show ip interface brief", "show ip route", "show ip ospf neighbor", "show ip protocols",
              "show ip nat translations", "show ip nat statistics", "show access-lists", "show running-config"],
    "R-BR1": ["show ip interface brief", "show ip route", "show ip ospf neighbor", "show ip protocols",
              "show ip dhcp binding", "show access-lists", "show running-config"],
    "R-ISP": ["show ip interface brief", "show ip route", "show running-config"],
    **{s: ["show vlan brief", "show interfaces trunk", "show mac address-table dynamic", "show running-config"]
       for s in SWITCHES},
}
TEMPLATE = ["show ip interface brief", "show ip route", "show ip ospf neighbor", "show ip protocols",
            "show ip dhcp binding", "show access-lists", "show running-config"]


def test_evidence_has_every_device(ev):
    assert set(ev) == set(ROUTERS + SWITCHES)


@pytest.mark.parametrize("dev", ROUTERS + SWITCHES)
def test_evidence_required_commands(ev, dev):
    missing = [c for c in REQUIRED[dev] if c not in ev[dev]]
    assert not missing


@advisory
@pytest.mark.parametrize("router", ROUTERS)
def test_evidence_full_template_on_every_router(ev, router):
    """The PDF template lists 7 commands and says 'repeat for all routers'."""
    missing = [c for c in TEMPLATE if c not in ev[router]]
    assert not missing


def test_evidence_no_cli_errors_or_pager(evidence):
    bad = [ln for ln in evidence.splitlines()
           if re.search(r"--More--|% Invalid|% Incomplete|% Ambiguous|% Unknown command|Translating ", ln)]
    assert not bad


# --- evidence <-> .pkt correspondence -------------------------------------------------

def _cfg_lines(text):
    lines = text.splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith("Current configuration"))
    return [ln.rstrip() for ln in lines[start + 1:] if ln.strip()]


@pytest.mark.parametrize("dev", ROUTERS + SWITCHES)
def test_evidence_running_config_is_from_this_pkt(ev, pkt, dev):
    got = _cfg_lines(ev[dev]["show running-config"])
    want = [ln.rstrip() for ln in pkt.devices[dev].running if ln.strip()]
    assert got == want


@pytest.mark.parametrize("router", ROUTERS)
def test_evidence_interface_brief_matches_pkt(ev, pkt, router):
    rows = {}
    for ln in ev[router]["show ip interface brief"].splitlines():
        m = re.match(r"^(\S+)\s+(\S+)\s+YES\s+\S+\s+(.+?)\s+(up|down)\s*$", ln)
        if m:
            rows[m.group(1)] = (m.group(2), m.group(3).strip(), m.group(4))
    for name, cfg in interfaces(pkt.devices[router].running).items():
        ip = next((ln.split()[2] for ln in cfg if ln.startswith("ip address ")), None)
        if ip:
            assert rows[name] == (ip, "up", "up"), name


OSPF_NEIGHBORS = {"R-HQ1": {"2.2.2.2"}, "R-BR1": {"2.2.2.2"}, "R-HQ2": {"1.1.1.1", "3.3.3.3"}}


@pytest.mark.parametrize("router", OSPF_NEIGHBORS)
def test_evidence_ospf_neighbors_full(ev, router):
    rows = re.findall(r"^(\d+\.\d+\.\d+\.\d+)\s+\d+\s+(\S+)", ev[router]["show ip ospf neighbor"], flags=re.M)
    assert {rid for rid, _ in rows} == OSPF_NEIGHBORS[router]
    assert all(state.startswith("FULL") for _, state in rows)


ROUTES = {
    "R-HQ1": {("O", "192.168.60.0/24"), ("O", "192.168.70.0/24"), ("O", "10.0.0.0/30"), ("O*E2", "0.0.0.0/0")},
    "R-BR1": {("O", f"192.168.{n}.0/24") for n in (10, 20, 30, 50)} | {("O", "10.0.0.4/30"), ("O*E2", "0.0.0.0/0")},
    "R-HQ2": {("O", f"192.168.{n}.0/24") for n in (10, 20, 30, 50, 60, 70)} | {("S*", "0.0.0.0/0")},
}


@pytest.mark.parametrize("router", ROUTES)
def test_evidence_routing_table(ev, router):
    got = set(re.findall(r"^(O\*E2|O|S\*)\s+(\S+/\d+)", ev[router]["show ip route"], flags=re.M))
    assert ROUTES[router] <= got


def test_evidence_isp_has_no_dynamic_routes(ev):
    assert not re.findall(r"^(O|O\*E2|S\*|D|R)\s", ev["R-ISP"]["show ip route"], flags=re.M)


def _pc_vlan(pkt, pc):
    for line in LINKS.splitlines():
        d1, p1, d2, p2 = line.split()
        if d1 == pc and d2 in PORTS:
            full = p2.replace("Fa", "FastEthernet")
            return PORTS[d2][full]
    return None


@pytest.mark.parametrize("router,pcs", [("R-HQ1", [p for p in PCS if p.startswith("HQ")]),
                                        ("R-BR1", [p for p in PCS if p.startswith("BR")])])
def test_evidence_dhcp_bindings_are_real_pcs_in_right_vlan(ev, pkt, router, pcs):
    owner = pkt.mac_owner()
    rows = re.findall(r"^(\d+\.\d+\.\d+\.\d+)\s+([0-9A-Fa-f.]{14})\s", ev[router]["show ip dhcp binding"], flags=re.M)
    assert sorted(owner.get(norm_mac(mac), "?") for _, mac in rows) == sorted(pcs)
    for ip, mac in rows:
        pc = owner[norm_mac(mac)]
        assert in_net(ip, f"192.168.{_pc_vlan(pkt, pc)}.0/24"), f"{pc} got {ip}"
        assert int(ip.split(".")[-1]) >= 21, f"{pc} got excluded address {ip}"


@pytest.mark.parametrize("sw", SWITCHES)
def test_evidence_mac_table_consistent_with_cabling(ev, pkt, sw):
    owner = pkt.mac_owner()
    for vlan, mac, port in re.findall(r"^\s*(\d+)\s+([0-9a-f.]{14})\s+DYNAMIC\s+(\S+)",
                                      ev[sw]["show mac address-table dynamic"], flags=re.M):
        dev = owner.get(norm_mac(mac))
        assert dev, f"{sw}: MAC {mac} does not exist in the .pkt"
        p = cli_port(port)
        full = p.replace("Fa", "FastEthernet").replace("G", "GigabitEthernet")
        if PORTS[sw].get(full) not in (None, "trunk"):
            assert pkt.neighbor(sw, p) == dev, f"{sw} {p}: {mac} belongs to {dev}"
            assert int(vlan) == PORTS[sw][full]


@advisory
@pytest.mark.parametrize("sw", SWITCHES)
def test_evidence_mac_table_shows_end_hosts(ev, pkt, sw):
    """Student 1 is assessed on MAC learning; the table should show PCs/servers on their access ports."""
    owner = pkt.mac_owner()
    hosts = [owner.get(norm_mac(m)) for m in re.findall(r"([0-9a-f]{4}\.[0-9a-f]{4}\.[0-9a-f]{4})",
                                                       ev[sw]["show mac address-table dynamic"])]
    assert any(h and pkt.devices[h].kind in ("Pc", "Server") for h in hosts), "only infrastructure MACs learned"


@pytest.mark.parametrize("sw", SWITCHES)
def test_evidence_cdp_matches_cabling(ev, pkt, sw):
    out = ev[sw].get("show cdp neighbors")
    if out is None:
        pytest.skip("no cdp output")
    for dev, local, remote in re.findall(r"^(\S+)\s+(Gig \d+/\d+|Fas \d+/\d+)\s+\d+\s+.*?\s(Gig \d+/\d+)(?:\.\d+)?\s*$",
                                         out, flags=re.M):
        assert pkt.neighbor(sw, cli_port(local.replace(" ", ""))) == dev


@pytest.mark.parametrize("sw", SWITCHES)
def test_evidence_vlan_brief_matches_ports(ev, sw):
    out = ev[sw]["show vlan brief"]
    membership, cur = {}, None
    for ln in out.splitlines():
        m = re.match(r"^(\d+)\s+\S+\s+active\s*(.*)$", ln)
        if m:
            cur = int(m.group(1))
            ports = m.group(2)
        elif cur is not None and ln.startswith(" " * 20):
            ports = ln
        else:
            continue
        for p in re.findall(r"(Fa\d+/\d+|Gig\d+/\d+)", ports):
            membership[p] = cur
    for port, want in PORTS[sw].items():
        if want != "trunk":
            assert membership.get(short_port(port)) == want, port


def test_evidence_nat_translation_is_real(ev):
    rows = re.findall(r"^(tcp|udp|icmp)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)", ev["R-HQ2"]["show ip nat translations"],
                      flags=re.M)
    assert rows
    for _, inside_global, inside_local, _, outside_global in rows:
        assert inside_global.startswith("203.0.113.2:")
        assert in_net(inside_local.split(":")[0], "192.168.0.0/16")
        assert outside_global.startswith("198.51.100.10")


@pytest.mark.parametrize("router,acl_line", [("R-BR1", "deny ip 192.168.70.0"), ("R-HQ1", "deny tcp 192.168.20.0")])
def test_evidence_deny_rules_were_exercised(ev, router, acl_line):
    line = next(ln for ln in ev[router]["show access-lists"].splitlines() if acl_line in ln)
    assert re.search(r"\((\d+) match", line), f"{router}: deny rule never matched"


@advisory
@pytest.mark.parametrize("router", ["R-BR1", "R-HQ1"])
def test_evidence_dhcp_through_acl_was_exercised(ev, router):
    """README step 2 says DHCP was re-verified behind the ACLs; the bootps permit line should have matches."""
    line = next(ln for ln in ev[router]["show access-lists"].splitlines() if "eq bootps" in ln)
    assert "match" in line, f"{router}: {line.strip()}"
