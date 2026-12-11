"""Layer 1: the final .pkt checked against every numbered requirement in the assignment PDF."""

import ipaddress
import re

import pytest

from acl import Flow, evaluate
from ptfile import blocks, in_net, interfaces

ROUTERS = ["R-HQ1", "R-HQ2", "R-BR1", "R-ISP"]
SWITCHES = ["SW-HQ1", "SW-HQ2", "SW-BR1", "SW-BR2"]
PCS = [f"HQ-PC{i}" for i in range(1, 8)] + [f"BR-PC{i}" for i in range(1, 5)]
SERVERS = ["DNS-WEB", "INTERNET-SERVER", "ADMIN-WEB"]
INTERNAL = ["R-HQ1", "R-HQ2", "R-BR1"]

LINKS = """R-HQ1 G0/0 SW-HQ1 G0/1
HQ-PC1 Fa0 SW-HQ1 Fa0/1
HQ-PC2 Fa0 SW-HQ1 Fa0/2
HQ-PC3 Fa0 SW-HQ1 Fa0/3
HQ-PC4 Fa0 SW-HQ1 Fa0/4
ADMIN-WEB Fa0 SW-HQ1 Fa0/5
SW-HQ1 G0/2 SW-HQ2 G0/1
HQ-PC5 Fa0 SW-HQ2 Fa0/1
HQ-PC6 Fa0 SW-HQ2 Fa0/2
HQ-PC7 Fa0 SW-HQ2 Fa0/3
DNS-WEB Fa0 SW-HQ2 Fa0/4
R-BR1 G0/0 SW-BR1 G0/1
BR-PC1 Fa0 SW-BR1 Fa0/1
BR-PC2 Fa0 SW-BR1 Fa0/2
SW-BR1 G0/2 SW-BR2 G0/1
BR-PC3 Fa0 SW-BR2 Fa0/1
BR-PC4 Fa0 SW-BR2 Fa0/2
R-HQ1 G0/1 R-HQ2 G0/0
R-HQ2 G0/1 R-BR1 G0/1
R-HQ2 G0/2 R-ISP G0/0
R-ISP G0/1 INTERNET-SERVER Fa0"""

VLANS = {10: "ADMIN", 20: "ENGINEERING", 30: "IT", 50: "SERVERS", 60: "BRANCH-STAFF", 70: "BRANCH-STUDENTS"}
HQ_VLANS, BR_VLANS = [10, 20, 30, 50], [60, 70]

PORTS = {
    "SW-HQ1": {"FastEthernet0/1": 10, "FastEthernet0/2": 10, "FastEthernet0/3": 20, "FastEthernet0/4": 30,
               "FastEthernet0/5": 10, "GigabitEthernet0/1": "trunk", "GigabitEthernet0/2": "trunk"},
    "SW-HQ2": {"FastEthernet0/1": 20, "FastEthernet0/2": 30, "FastEthernet0/3": 30, "FastEthernet0/4": 50,
               "GigabitEthernet0/1": "trunk"},
    "SW-BR1": {"FastEthernet0/1": 60, "FastEthernet0/2": 60, "GigabitEthernet0/1": "trunk",
               "GigabitEthernet0/2": "trunk"},
    "SW-BR2": {"FastEthernet0/1": 70, "FastEthernet0/2": 70, "GigabitEthernet0/1": "trunk"},
}

ROUTER_IPS = [
    ("R-HQ1", "GigabitEthernet0/0.10", "192.168.10.1", "255.255.255.0", 10),
    ("R-HQ1", "GigabitEthernet0/0.20", "192.168.20.1", "255.255.255.0", 20),
    ("R-HQ1", "GigabitEthernet0/0.30", "192.168.30.1", "255.255.255.0", 30),
    ("R-HQ1", "GigabitEthernet0/0.50", "192.168.50.1", "255.255.255.0", 50),
    ("R-BR1", "GigabitEthernet0/0.60", "192.168.60.1", "255.255.255.0", 60),
    ("R-BR1", "GigabitEthernet0/0.70", "192.168.70.1", "255.255.255.0", 70),
    ("R-HQ1", "GigabitEthernet0/1", "10.0.0.5", "255.255.255.252", None),
    ("R-HQ2", "GigabitEthernet0/0", "10.0.0.6", "255.255.255.252", None),
    ("R-HQ2", "GigabitEthernet0/1", "10.0.0.1", "255.255.255.252", None),
    ("R-BR1", "GigabitEthernet0/1", "10.0.0.2", "255.255.255.252", None),
    ("R-ISP", "GigabitEthernet0/0", "203.0.113.1", "255.255.255.252", None),
    ("R-HQ2", "GigabitEthernet0/2", "203.0.113.2", "255.255.255.252", None),
    ("R-ISP", "GigabitEthernet0/1", "198.51.100.1", "255.255.255.0", None),
]

SERVER_IPS = {
    "INTERNET-SERVER": ("198.51.100.10", "255.255.255.0", "198.51.100.1"),
    "DNS-WEB": ("192.168.50.10", "255.255.255.0", "192.168.50.1"),
    "ADMIN-WEB": ("192.168.10.10", "255.255.255.0", "192.168.10.1"),
}

POOLS = {
    "HQ-ADMIN": ("192.168.10.0", "192.168.10.1"),
    "HQ-ENGINEERING": ("192.168.20.0", "192.168.20.1"),
    "HQ-IT": ("192.168.30.0", "192.168.30.1"),
    "BRANCH-STAFF": ("192.168.60.0", "192.168.60.1"),
    "BRANCH-STUDENTS": ("192.168.70.0", "192.168.70.1"),
}

LANS = ["192.168.10.0/24", "192.168.20.0/24", "192.168.30.0/24", "192.168.50.0/24", "192.168.60.0/24",
        "192.168.70.0/24"]


def ifaces(pkt, dev):
    return interfaces(pkt.devices[dev].running)


def ip_of(lines):
    for ln in lines:
        m = re.match(r"ip address (\S+) (\S+)$", ln)
        if m:
            return m.groups()
    return None


# --- Section 4: required devices -------------------------------------------------

@pytest.mark.parametrize("name,kind,model", [(r, "Router", "2911") for r in ROUTERS]
                         + [(s, "Switch", "2960-24TT") for s in SWITCHES]
                         + [(p, "Pc", "PC-PT") for p in PCS]
                         + [(s, "Server", "Server-PT") for s in SERVERS])
def test_s4_device_present_with_model(pkt, name, kind, model):
    d = pkt.devices.get(name)
    assert d, f"{name} missing"
    assert (d.kind, d.model) == (kind, model)


def test_s4_no_unexpected_logical_devices(pkt):
    expected = set(ROUTERS + SWITCHES + PCS + SERVERS)
    extra = {n for n, d in pkt.devices.items() if n not in expected and d.kind != "Power Distribution Device"}
    assert not extra


@pytest.mark.parametrize("name", ROUTERS + SWITCHES)
def test_s4_ios_hostname_matches(pkt, name):
    assert f"hostname {name}" in pkt.devices[name].running


# --- Sections 6-8: exact physical connections -------------------------------------

def test_s6_8_exact_cabling(pkt):
    want = {frozenset([(a, pa), (b, pb)]) for a, pa, b, pb in (l.split() for l in LINKS.splitlines())}
    have = {pair for pair, _ in pkt.links}
    assert have - want == set(), "extra links"
    assert want - have == set(), "missing links"


def test_s8_copper_straight_through(pkt):
    assert {t for _, t in pkt.links} == {"eStraightThrough"}


# --- Section 9: VLANs --------------------------------------------------------------

@pytest.mark.parametrize("sw,vids", [("SW-HQ1", HQ_VLANS), ("SW-HQ2", HQ_VLANS), ("SW-BR1", BR_VLANS),
                                     ("SW-BR2", BR_VLANS)])
def test_s9_vlans_exist_with_names(pkt, sw, vids):
    vlans = pkt.devices[sw].vlans
    for v in vids:
        assert vlans.get(v) == VLANS[v], f"{sw} VLAN {v}: {vlans.get(v)!r}"


# --- Sections 10-11: access ports and trunks ---------------------------------------

@pytest.mark.parametrize("sw,port,want", [(s, p, v) for s, m in PORTS.items() for p, v in m.items()])
def test_s10_11_port_assignment(pkt, sw, port, want):
    cfg = ifaces(pkt, sw)[port]
    assert "shutdown" not in cfg
    if want == "trunk":
        assert "switchport mode trunk" in cfg
    else:
        assert f"switchport access vlan {want}" in cfg
        assert "switchport mode access" in cfg


@pytest.mark.parametrize("sw,vids", [("SW-HQ1", HQ_VLANS), ("SW-HQ2", HQ_VLANS), ("SW-BR1", BR_VLANS),
                                     ("SW-BR2", BR_VLANS)])
def test_s10_11_trunks_carry_required_vlans(pkt, sw, vids):
    for port, want in PORTS[sw].items():
        if want != "trunk":
            continue
        allowed = [ln for ln in ifaces(pkt, sw)[port] if ln.startswith("switchport trunk allowed vlan")]
        if allowed:
            listed = {int(x) for x in allowed[0].split()[-1].split(",")}
            assert set(vids) <= listed, f"{sw} {port} allows {listed}"


# --- Sections 12-15: router interfaces ----------------------------------------------

@pytest.mark.parametrize("router", ["R-HQ1", "R-BR1"])
def test_s12_13_trunk_parent_interface_up(pkt, router):
    cfg = ifaces(pkt, router)["GigabitEthernet0/0"]
    assert "shutdown" not in cfg
    assert ip_of(cfg) is None


@pytest.mark.parametrize("router,iface,ip,mask,vlan", ROUTER_IPS)
def test_s12_15_router_interface_addressing(pkt, router, iface, ip, mask, vlan):
    cfg = ifaces(pkt, router).get(iface)
    assert cfg is not None, f"{router} {iface} not configured"
    assert ip_of(cfg) == (ip, mask)
    assert "shutdown" not in cfg
    if vlan:
        assert f"encapsulation dot1Q {vlan}" in cfg


@pytest.mark.parametrize("router,iface", [("R-HQ1", "GigabitEthernet0/1"), ("R-HQ2", "GigabitEthernet0/0"),
                                          ("R-HQ2", "GigabitEthernet0/1"), ("R-HQ2", "GigabitEthernet0/2"),
                                          ("R-BR1", "GigabitEthernet0/1"), ("R-ISP", "GigabitEthernet0/0"),
                                          ("R-ISP", "GigabitEthernet0/1")])
def test_s14_15_physical_wan_ports_not_shutdown(pkt, router, iface):
    assert "shutdown" not in ifaces(pkt, router)[iface]


# --- Sections 15-17: servers, HTTP, DNS --------------------------------------------

@pytest.mark.parametrize("name", SERVERS)
def test_s15_16_server_static_addressing(pkt, name):
    d = pkt.devices[name]
    ip, mask, gw = SERVER_IPS[name]
    assert not d.nic.dhcp, "server must be static"
    assert (d.nic.ip, d.nic.mask) == (ip, mask)
    assert d.gateway == gw


@pytest.mark.parametrize("name,dns_on", [("DNS-WEB", True), ("ADMIN-WEB", False), ("INTERNET-SERVER", False)])
def test_s15_17_server_services(pkt, name, dns_on):
    s = pkt.devices[name].server
    assert s.http_enabled
    if dns_on:
        assert s.dns_enabled


@pytest.mark.parametrize("name", SERVERS)
def test_servers_do_not_run_dhcp(pkt, name):
    assert not pkt.devices[name].server.dhcp_enabled, "a server DHCP pool would compete with the routers"


def test_s15_internet_page_text(pkt):
    assert any(t == "CMPS301 External Internet Server" for t in pkt.devices["INTERNET-SERVER"].server.pages)


def test_s17_internal_portal_text(pkt):
    pages = pkt.devices["DNS-WEB"].server.pages
    assert any("CMPS301 Engineering Corporation" in t and "Internal Network Web Portal" in t for t in pages)


def test_admin_web_page_text(pkt):
    assert any("CMPS301 Administration Web Server" in t for t in pkt.devices["ADMIN-WEB"].server.pages)


def test_s17_dns_records(pkt):
    records = {(n.lower(), ip) for n, t, ip in pkt.devices["DNS-WEB"].server.dns_records if t == "A-REC"}
    assert records == {("www.cmps301.local", "192.168.50.10"), ("dns.cmps301.local", "192.168.50.10"),
                       ("www.admin.local", "192.168.10.10")}


# --- Section 18: DHCP ---------------------------------------------------------------

def _pools(pkt):
    out = {}
    for r in INTERNAL:
        for hdr, sub in blocks(pkt.devices[r].running, r"^ip dhcp pool ").items():
            out[hdr.split()[-1]] = (r, sub)
    return out


@pytest.mark.parametrize("pool", POOLS)
def test_s18_dhcp_pool(pkt, pool):
    pools = _pools(pkt)
    assert pool in pools, f"pool {pool} missing"
    router, sub = pools[pool]
    net, gw = POOLS[pool]
    assert f"network {net} 255.255.255.0" in sub
    assert f"default-router {gw}" in sub
    assert "dns-server 192.168.50.10" in sub
    connected = [ip_of(c) for c in ifaces(pkt, router).values() if ip_of(c)]
    assert any(ip == gw for ip, _ in connected), f"{router} has no interface in {net}/24 to serve {pool}"


@pytest.mark.parametrize("net", ["192.168.10", "192.168.20", "192.168.30", "192.168.60", "192.168.70"])
def test_s18_dhcp_exclusions(pkt, net):
    excl = [ln for r in INTERNAL for ln in pkt.devices[r].running if ln.startswith("ip dhcp excluded-address")]
    assert f"ip dhcp excluded-address {net}.1 {net}.20" in excl


@pytest.mark.parametrize("pc", PCS)
def test_s18_pcs_use_dhcp(pkt, pc):
    assert pkt.devices[pc].nic.dhcp


# --- Section 19: OSPF ---------------------------------------------------------------

def _ospf(pkt, r):
    return blocks(pkt.devices[r].running, r"^router ospf ")


@pytest.mark.parametrize("router", INTERNAL)
def test_s19_ospf_process_1_area_0(pkt, router):
    procs = _ospf(pkt, router)
    assert list(procs) == ["router ospf 1"]
    nets = [ln for ln in procs["router ospf 1"] if ln.startswith("network ")]
    assert nets and all(ln.endswith("area 0") for ln in nets)


@pytest.mark.parametrize("router", INTERNAL)
def test_s19_ospf_covers_all_internal_connected_networks(pkt, router):
    nets = []
    for ln in _ospf(pkt, router)["router ospf 1"]:
        m = re.match(r"network (\S+) (\S+) area", ln)
        if m:
            nets.append(m.groups())
    for name, cfg in ifaces(pkt, router).items():
        addr = ip_of(cfg)
        if not addr or addr[0].startswith("203.0.113."):
            continue
        covered = any(
            ipaddress.ip_address(addr[0]) in ipaddress.ip_network(
                f"{n}/{'.'.join(str(255 - int(o)) for o in w.split('.'))}", strict=False)
            for n, w in nets)
        assert covered, f"{router} {name} {addr[0]} not advertised in OSPF"


def test_s19_isp_not_in_ospf(pkt):
    assert not _ospf(pkt, "R-ISP")


def test_s19_ospf_not_running_toward_isp(pkt):
    for ln in _ospf(pkt, "R-HQ2")["router ospf 1"]:
        assert "203.0.113" not in ln


@pytest.mark.parametrize("router,ifs", [("R-HQ1", ["GigabitEthernet0/0.10", "GigabitEthernet0/0.20",
                                                   "GigabitEthernet0/0.30", "GigabitEthernet0/0.50"]),
                                        ("R-BR1", ["GigabitEthernet0/0.60", "GigabitEthernet0/0.70"])])
def test_ospf_lan_interfaces_passive(pkt, router, ifs):
    sub = _ospf(pkt, router)["router ospf 1"]
    for i in ifs:
        assert f"passive-interface {i}" in sub or "passive-interface default" in sub


# --- Section 20: default route -------------------------------------------------------

def test_s20_default_route_on_edge(pkt):
    assert any(re.match(r"ip route 0\.0\.0\.0 0\.0\.0\.0 203\.0\.113\.1\s*$", ln) for ln in pkt.devices["R-HQ2"].running)


def test_s20_default_route_propagated(pkt):
    assert "default-information originate" in _ospf(pkt, "R-HQ2")["router ospf 1"]


# --- Section 21: NAT/PAT ----------------------------------------------------------------

def test_s21_nat_interfaces(pkt):
    i = ifaces(pkt, "R-HQ2")
    assert "ip nat inside" in i["GigabitEthernet0/0"]
    assert "ip nat inside" in i["GigabitEthernet0/1"]
    assert "ip nat outside" in i["GigabitEthernet0/2"]


def _nat_acl(pkt):
    for ln in pkt.devices["R-HQ2"].running:
        m = re.match(r"ip nat inside source list (\S+) interface GigabitEthernet0/2 overload", ln)
        if m:
            return m.group(1)
    return None


def test_s21_pat_overload_on_g0_2(pkt):
    assert _nat_acl(pkt)


@pytest.mark.parametrize("lan", LANS)
def test_s21_nat_acl_covers_lan(pkt, lan):
    acl = _nat_acl(pkt)
    host = str(ipaddress.ip_network(lan).network_address + 21)
    for ln in pkt.devices["R-HQ2"].running:
        m = re.match(rf"access-list {acl} (permit|deny) (\S+)(?: (\S+))?$", ln)
        if not m:
            continue
        action, net, wc = m.groups()
        mask = ".".join(str(255 - int(o)) for o in (wc or "0.0.0.0").split("."))
        if net == "any" or in_net(host, f"{net}/{mask}"):
            assert action == "permit", ln
            return
    pytest.fail(f"{lan} not matched by NAT ACL {acl}")


# --- Section 22-23: ACL policy and connectivity matrix (path-aware static evaluation) ---

SUBNET_GW = {
    "192.168.10.0/24": ("R-HQ1", "GigabitEthernet0/0.10"),
    "192.168.20.0/24": ("R-HQ1", "GigabitEthernet0/0.20"),
    "192.168.30.0/24": ("R-HQ1", "GigabitEthernet0/0.30"),
    "192.168.50.0/24": ("R-HQ1", "GigabitEthernet0/0.50"),
    "192.168.60.0/24": ("R-BR1", "GigabitEthernet0/0.60"),
    "192.168.70.0/24": ("R-BR1", "GigabitEthernet0/0.70"),
    "198.51.100.0/24": ("R-ISP", "GigabitEthernet0/1"),
}
UPLINK = {"R-HQ1": ("GigabitEthernet0/1", "GigabitEthernet0/0"), "R-BR1": ("GigabitEthernet0/1", "GigabitEthernet0/1"),
          "R-ISP": ("GigabitEthernet0/0", "GigabitEthernet0/2")}


def _path(src_ip, dst_ip):
    """(router, interface, direction) hops for this hub-and-spoke topology."""
    s = next(v for k, v in SUBNET_GW.items() if in_net(src_ip, k))
    d = next(v for k, v in SUBNET_GW.items() if in_net(dst_ip, k))
    if s[0] == d[0]:
        return [(s[0], s[1], "in"), (d[0], d[1], "out")]
    s_up, hq2_s = UPLINK[s[0]]
    d_up, hq2_d = UPLINK[d[0]]
    return [(s[0], s[1], "in"), (s[0], s_up, "out"), ("R-HQ2", hq2_s, "in"), ("R-HQ2", hq2_d, "out"),
            (d[0], d_up, "in"), (d[0], d[1], "out")]


def _acls(pkt, router):
    out = {}
    for hdr, sub in blocks(pkt.devices[router].running, r"^ip access-list extended ").items():
        out[hdr.split()[-1]] = sub
    return out


def _forward(pkt, flow):
    for router, iface, direction in _path(flow.src, flow.dst):
        for ln in ifaces(pkt, router).get(iface, []):
            m = re.match(rf"ip access-group (\S+) {direction}$", ln)
            if m:
                action, line = evaluate(_acls(pkt, router)[m.group(1)], flow)
                if action == "deny":
                    return False, f"{router} {iface} {direction}: {line}"
    return True, "permitted"


def _round_trip(pkt, proto, src, dst, dport=None):
    ok, why = _forward(pkt, Flow(proto, src, dst, dport))
    if not ok:
        return False, why
    ok, why = _forward(pkt, Flow(proto, dst, src, 49152 if dport else None))
    return ok, ("reply " + why) if not ok else why


H = {"ADMIN": "192.168.10.21", "ADMIN-WEB": "192.168.10.10", "ENGINEERING": "192.168.20.21", "IT": "192.168.30.21",
     "SERVER": "192.168.50.10", "BRANCH-STAFF": "192.168.60.21", "BRANCH-STUDENTS": "192.168.70.21",
     "INTERNET-SERVER": "198.51.100.10"}

MATRIX = [
    (1, "ADMIN", "ENGINEERING", "icmp", None, True),
    (2, "ADMIN", "IT", "icmp", None, True),
    (3, "ADMIN", "SERVER", "icmp", None, True),
    (4, "ENGINEERING", "ADMIN", "icmp", None, True),
    (5, "ENGINEERING", "IT", "icmp", None, True),
    (6, "ENGINEERING", "SERVER", "icmp", None, True),
    (7, "IT", "ADMIN", "icmp", None, True),
    (8, "IT", "ENGINEERING", "icmp", None, True),
    (9, "IT", "SERVER", "icmp", None, True),
    (10, "BRANCH-STAFF", "ADMIN", "icmp", None, True),
    (11, "BRANCH-STAFF", "SERVER", "icmp", None, True),
    (12, "BRANCH-STUDENTS", "ADMIN", "icmp", None, False),
    (12, "BRANCH-STUDENTS", "ADMIN-WEB", "tcp", 80, False),
    (12, "BRANCH-STUDENTS", "ADMIN-WEB", "udp", 53, False),
    (12, "BRANCH-STUDENTS", "ADMIN-WEB", "udp", 67, False),
    (13, "BRANCH-STUDENTS", "SERVER", "tcp", 80, True),
    (13, "BRANCH-STUDENTS", "SERVER", "icmp", None, True),
    (14, "BRANCH-STUDENTS", "SERVER", "udp", 53, True),
    (14, "BRANCH-STUDENTS", "SERVER", "tcp", 53, True),
    (15, "BRANCH-STUDENTS", "INTERNET-SERVER", "icmp", None, True),
    (15, "BRANCH-STUDENTS", "INTERNET-SERVER", "tcp", 80, True),
    (16, "ENGINEERING", "ADMIN-WEB", "tcp", 80, False),
    (16, "ENGINEERING", "ADMIN-WEB", "icmp", None, True),
    (16, "ENGINEERING", "ADMIN-WEB", "tcp", 443, True),
]


@pytest.mark.parametrize("n,src,dst,proto,port,expect", MATRIX,
                         ids=[f"T{n}-{s}->{d}-{p}{port or ''}" for n, s, d, p, port, _ in MATRIX])
def test_s22_23_matrix_acl_path(pkt, n, src, dst, proto, port, expect):
    ok, why = _round_trip(pkt, proto, H[src], H[dst], port)
    assert ok == expect, why


@pytest.mark.parametrize("router,iface", [("R-BR1", "GigabitEthernet0/0.70"), ("R-HQ1", "GigabitEthernet0/0.20")])
def test_dhcp_not_blocked_by_inbound_acl(pkt, router, iface):
    for ln in ifaces(pkt, router)[iface]:
        m = re.match(r"ip access-group (\S+) in$", ln)
        if m:
            entries = _acls(pkt, router)[m.group(1)]
            assert evaluate(entries, Flow("udp", "0.0.0.0", "255.255.255.255", 67))[0] == "permit"
            assert evaluate(entries, Flow("udp", "192.168.70.21", "192.168.70.1", 67))[0] == "permit"


# --- Saved configuration ---------------------------------------------------------------

@pytest.mark.parametrize("router", ROUTERS)
def test_router_config_saved(pkt, router):
    d = pkt.devices[router]
    assert d.running == d.startup, "running-config differs from startup-config (write memory missing)"


def _meaning(lines):
    """Order-insensitive meaningful config lines, ignoring IOS defaults and formatting."""
    out, ctx = set(), ""
    noise = re.compile(r"^(!|exit|end|no shutdown|spanning-tree extend system-id|line |login|"
                       r"no service |service |version |vlan \d+|name )")
    for ln in lines:
        s = ln.strip()
        if not s or noise.match(s):
            continue
        if not ln.startswith(" "):
            ctx = s if s.startswith("interface ") else ""
            if s.startswith("interface "):
                continue
        out.add((ctx, s) if ln.startswith(" ") else ("", s))
    return out


@pytest.mark.parametrize("sw", SWITCHES)
def test_switch_config_saved_semantically(pkt, sw):
    d = pkt.devices[sw]
    assert _meaning(d.running) == _meaning(d.startup)
