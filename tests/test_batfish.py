"""Layer 3: Batfish simulation of the exported configs (routing, NAT, ACLs, end-to-end flows).

Needs a Batfish service:  docker run -d -p 127.0.0.1:9996-9997:9996-9997 batfish/allinone
"""

import socket
from pathlib import Path

import pytest

from batfish_snapshot import build
from conftest import FINAL_PKT, ROOT

pybatfish = pytest.importorskip("pybatfish")
from pybatfish.client.session import Session  # noqa: E402
from pybatfish.datamodel.flow import HeaderConstraints, PathConstraints  # noqa: E402

SNAP_DIR = Path("/tmp/bf-snap")
PART3_PKT = ROOT / "services" / "EnterpriseNetwork_Part3.pkt"

HOST = {"ADMIN": ("hq-pc1", "192.168.10.21"), "ADMIN-WEB": ("admin-web", "192.168.10.10"),
        "ENGINEERING": ("hq-pc3", "192.168.20.21"), "IT": ("hq-pc4", "192.168.30.21"),
        "SERVER": ("dns-web", "192.168.50.10"), "BRANCH-STAFF": ("br-pc1", "192.168.60.21"),
        "BRANCH-STUDENTS": ("br-pc3", "192.168.70.21"), "INTERNET-SERVER": ("internet-server", "198.51.100.10")}

ALL_HOSTS = ["hq-pc1", "hq-pc2", "hq-pc3", "hq-pc4", "hq-pc5", "hq-pc6", "hq-pc7", "admin-web", "dns-web",
             "br-pc1", "br-pc2", "br-pc3", "br-pc4"]
ADMIN_HOSTS = "192.168.10.10, 192.168.10.21, 192.168.10.22"


@pytest.fixture(scope="module")
def bf():
    try:
        socket.create_connection(("localhost", 9996), timeout=2).close()
    except OSError:
        pytest.skip("Batfish service not running on localhost:9996")
    s = Session(host="localhost")
    s.set_network("cmps301-tests")
    s.init_snapshot(str(build(FINAL_PKT, SNAP_DIR / "final")), name="final", overwrite=True)
    s.init_snapshot(str(build(PART3_PKT, SNAP_DIR / "part3")), name="part3", overwrite=True)
    s.set_snapshot("final")
    return s


def proto_headers(proto, src_ip, dst_ip, port):
    h = {"srcIps": src_ip, "dstIps": dst_ip, "ipProtocols": [proto]}
    if proto == "icmp":
        h.update(icmpTypes=[8], icmpCodes=[0])
    else:
        h.update(dstPorts=str(port))
    return HeaderConstraints(**h)


def round_trip(bf, src, dst, proto, port):
    node, src_ip = HOST[src]
    _, dst_ip = HOST[dst]
    ans = bf.q.bidirectionalTraceroute(startLocation=node, headers=proto_headers(proto, src_ip, dst_ip, port)).answer()
    row = ans.frame().iloc[0]
    fwd = [str(t.disposition) for t in row.Forward_Traces]
    rev = [str(t.disposition) for t in (row.Reverse_Traces or [])]
    ok = all(d == "ACCEPTED" for d in fwd) and bool(rev) and all(d == "ACCEPTED" for d in rev)
    return ok, fwd, rev, row


# --- model sanity ----------------------------------------------------------------------

def test_bf_all_files_parse_cleanly(bf):
    status = bf.q.fileParseStatus().answer().frame()
    assert set(status.Status) == {"PASSED"}
    assert bf.q.parseWarning().answer().frame().empty
    assert bf.q.initIssues().answer().frame().empty


def test_bf_vlan_adjacency_inferred_from_switches(bf):
    edges = bf.q.layer3Edges().answer().frame()
    pairs = {(str(r.Interface), str(r.Remote_Interface)) for r in edges.itertuples()}
    assert ("r-br1[GigabitEthernet0/0.70]", "br-pc4[FastEthernet0]") in pairs
    assert ("r-hq1[GigabitEthernet0/0.50]", "dns-web[FastEthernet0]") in pairs
    assert ("r-hq1[GigabitEthernet0/0.10]", "admin-web[FastEthernet0]") in pairs


# --- routing ---------------------------------------------------------------------------

def test_bf_ospf_adjacencies(bf):
    s = bf.q.ospfSessionCompatibility().answer().frame()
    links = {frozenset([str(r.Interface).split("[")[0], str(r.Remote_Interface).split("[")[0]])
             for r in s.itertuples() if r.Session_Status == "ESTABLISHED"}
    assert links == {frozenset(["r-hq1", "r-hq2"]), frozenset(["r-br1", "r-hq2"])}


@pytest.mark.parametrize("node,network,protocol", [
    ("r-hq1", "0.0.0.0/0", "ospfE2"), ("r-br1", "0.0.0.0/0", "ospfE2"), ("r-hq2", "0.0.0.0/0", "static"),
    *[("r-hq1", f"192.168.{n}.0/24", "ospf") for n in (60, 70)],
    *[("r-br1", f"192.168.{n}.0/24", "ospf") for n in (10, 20, 30, 50)],
    *[("r-hq2", f"192.168.{n}.0/24", "ospf") for n in (10, 20, 30, 50, 60, 70)],
])
def test_bf_route_learned(bf, node, network, protocol):
    r = bf.q.routes(nodes=node, network=network).answer().frame()
    assert protocol in set(r.Protocol), f"{node} {network}: {set(r.Protocol)}"


def test_bf_isp_learns_no_internal_routes(bf):
    r = bf.q.routes(nodes="r-isp").answer().frame()
    assert set(r.Protocol) <= {"connected", "local"}


# --- ACL quality -----------------------------------------------------------------------

def test_bf_no_shadowed_acl_lines(bf):
    lines = bf.q.filterLineReachability().answer().frame()
    assert lines.empty, lines[["Sources", "Unreachable_Line", "Blocking_Lines"]].to_string()


@pytest.mark.parametrize("acl", ["ACL-BRANCH-STUDENTS", "ACL-ENGINEERING"])
def test_bf_dhcp_discover_permitted(bf, acl):
    h = HeaderConstraints(srcIps="0.0.0.0", dstIps="255.255.255.255", ipProtocols=["udp"], srcPorts="68",
                          dstPorts="67")
    r = bf.q.testFilters(filters=acl, headers=h).answer().frame()
    assert set(r.Action) == {"PERMIT"}


# --- connectivity matrix (round trip, like a real ping/HTTP session) --------------------

MATRIX = [
    (1, "ADMIN", "ENGINEERING", "icmp", None, True), (2, "ADMIN", "IT", "icmp", None, True),
    (3, "ADMIN", "SERVER", "icmp", None, True), (3, "ADMIN", "SERVER", "tcp", 80, True),
    (4, "ENGINEERING", "ADMIN", "icmp", None, True), (5, "ENGINEERING", "IT", "icmp", None, True),
    (6, "ENGINEERING", "SERVER", "icmp", None, True), (6, "ENGINEERING", "SERVER", "tcp", 80, True),
    (7, "IT", "ADMIN", "icmp", None, True), (8, "IT", "ENGINEERING", "icmp", None, True),
    (9, "IT", "SERVER", "icmp", None, True), (9, "IT", "SERVER", "tcp", 80, True),
    (10, "BRANCH-STAFF", "ADMIN", "icmp", None, True), (10, "BRANCH-STAFF", "ADMIN-WEB", "tcp", 80, True),
    (11, "BRANCH-STAFF", "SERVER", "icmp", None, True), (11, "BRANCH-STAFF", "SERVER", "tcp", 80, True),
    (12, "BRANCH-STUDENTS", "ADMIN", "icmp", None, False),
    (12, "BRANCH-STUDENTS", "ADMIN-WEB", "tcp", 80, False),
    (13, "BRANCH-STUDENTS", "SERVER", "tcp", 80, True), (13, "BRANCH-STUDENTS", "SERVER", "icmp", None, True),
    (14, "BRANCH-STUDENTS", "SERVER", "udp", 53, True),
    (15, "BRANCH-STUDENTS", "INTERNET-SERVER", "icmp", None, True),
    (15, "BRANCH-STUDENTS", "INTERNET-SERVER", "tcp", 80, True),
    (16, "ENGINEERING", "ADMIN-WEB", "tcp", 80, False),
    (16, "ENGINEERING", "ADMIN-WEB", "icmp", None, True),
]


@pytest.mark.parametrize("n,src,dst,proto,port,expect", MATRIX,
                         ids=[f"T{n}-{s}->{d}-{p}{port or ''}" for n, s, d, p, port, _ in MATRIX])
def test_bf_matrix(bf, n, src, dst, proto, port, expect):
    ok, fwd, rev, row = round_trip(bf, src, dst, proto, port)
    assert ok == expect, f"forward={fwd} reverse={rev}\n{row.Forward_Traces[0]}"


@pytest.mark.parametrize("src", ["ADMIN", "ENGINEERING", "IT", "SERVER", "BRANCH-STAFF", "BRANCH-STUDENTS"])
def test_bf_every_lan_reaches_internet_through_pat(bf, src):
    ok, fwd, rev, row = round_trip(bf, src, "INTERNET-SERVER", "tcp", 80)
    assert ok, f"forward={fwd} reverse={rev}"
    assert "SOURCE_NAT" in str(row.Forward_Traces[0]) and "203.0.113.2" in str(row.Forward_Traces[0])


# --- exhaustive guarantees (symbolic search over the whole header space) ----------------

def _reach(bf, start, actions, snapshot="final", **headers):
    return bf.q.reachability(pathConstraints=PathConstraints(startLocation=start),
                             headers=HeaderConstraints(**headers), actions=actions).answer(snapshot=snapshot).frame()


def test_bf_no_student_packet_of_any_kind_reaches_admin(bf):
    assert _reach(bf, "/br-pc[34]/", "SUCCESS", dstIps="192.168.10.0/24").empty


def test_bf_no_engineering_http_reaches_admin(bf):
    assert _reach(bf, "/hq-pc[35]/", "SUCCESS", dstIps="192.168.10.0/24", ipProtocols=["tcp"], dstPorts="80").empty


@pytest.mark.parametrize("proto,ports", [("tcp", "0-79,81-65535"), ("udp", None), ("icmp", None)])
def test_bf_all_other_engineering_traffic_reaches_admin(bf, proto, ports):
    h = {"dstIps": ADMIN_HOSTS, "ipProtocols": [proto]}
    if ports:
        h["dstPorts"] = ports
    assert _reach(bf, "/hq-pc[35]/", "FAILURE", **h).empty


@pytest.mark.parametrize("proto,port", [("tcp", "80"), ("udp", "53"), ("tcp", "53")])
def test_bf_students_always_reach_web_and_dns(bf, proto, port):
    assert _reach(bf, "/br-pc[34]/", "FAILURE", dstIps="192.168.50.10", ipProtocols=[proto], dstPorts=port).empty


def test_bf_every_host_reaches_internet_web(bf):
    assert _reach(bf, "/" + "|".join(ALL_HOSTS) + "/", "FAILURE", dstIps="198.51.100.10", ipProtocols=["tcp"],
                  dstPorts="80").empty


# --- Part 4 changed nothing beyond the required policy -----------------------------------

def _diff(bf, start, **headers):
    return bf.q.differentialReachability(pathConstraints=PathConstraints(startLocation=start),
                                         headers=HeaderConstraints(**headers)).answer(
        snapshot="final", reference_snapshot="part3").frame()


ALL_DESTS = "192.168.0.0/16, 10.0.0.0/8, 203.0.113.0/30, 198.51.100.0/24"


def test_bf_acls_only_change_student_to_admin_and_engineering_http(bf):
    others = "/" + "|".join(h for h in ALL_HOSTS if h not in ("br-pc3", "br-pc4", "hq-pc3", "hq-pc5")) + "/"
    assert _diff(bf, others, dstIps=ALL_DESTS).empty, "hosts outside the policy changed behaviour"
    non_admin = "192.168.20.0/24, 192.168.30.0/24, 192.168.50.0/24, 192.168.60.0/24, 192.168.70.0/24, " \
                "10.0.0.0/8, 203.0.113.0/30, 198.51.100.0/24"
    assert _diff(bf, "/br-pc[34]/", dstIps=non_admin).empty, "students lost access to something other than Admin"
    assert _diff(bf, "/hq-pc[35]/", dstIps=non_admin).empty, "engineering lost access outside Admin"
    assert _diff(bf, "/hq-pc[35]/", dstIps="192.168.10.0/24", ipProtocols=["tcp"], dstPorts="0-79,81-65535").empty
    assert _diff(bf, "/hq-pc[35]/", dstIps="192.168.10.0/24", ipProtocols=["udp", "icmp"]).empty


def test_bf_policy_flows_did_change(bf):
    assert not _diff(bf, "/br-pc[34]/", dstIps="192.168.10.0/24").empty
    assert not _diff(bf, "/hq-pc[35]/", dstIps="192.168.10.0/24", ipProtocols=["tcp"], dstPorts="80").empty
