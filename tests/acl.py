"""Minimal evaluator for the IOS extended ACL syntax used in this project."""

import ipaddress
from dataclasses import dataclass

PORTS = {"www": 80, "domain": 53, "bootps": 67, "bootpc": 68, "https": 443, "telnet": 23, "ftp": 21}


@dataclass(frozen=True)
class Flow:
    proto: str  # ip | icmp | tcp | udp
    src: str
    dst: str
    dport: int | None = None


def _addr(tokens):
    t = tokens.pop(0)
    if t == "any":
        return ipaddress.ip_network("0.0.0.0/0")
    if t == "host":
        return ipaddress.ip_network(tokens.pop(0) + "/32")
    wildcard = tokens.pop(0)
    mask = ".".join(str(255 - int(o)) for o in wildcard.split("."))
    return ipaddress.ip_network(f"{t}/{mask}", strict=False)


def _port(tokens):
    if tokens and tokens[0] == "eq":
        tokens.pop(0)
        p = tokens.pop(0)
        return PORTS[p] if p in PORTS else int(p)
    return None


def parse_entry(line: str):
    tokens = line.split()
    if tokens and tokens[0].isdigit():
        tokens.pop(0)
    action, proto = tokens.pop(0), tokens.pop(0)
    src = _addr(tokens)
    sport = _port(tokens)
    dst = _addr(tokens)
    dport = _port(tokens)
    if tokens or sport is not None:
        raise ValueError(f"unsupported ACL syntax: {line!r}")
    return action, proto, src, dst, dport


def evaluate(entries, flow: Flow):
    """Return (action, matched_line) using first-match semantics with implicit deny."""
    for line in entries:
        action, proto, src, dst, dport = parse_entry(line)
        if proto != "ip" and proto != flow.proto:
            continue
        if ipaddress.ip_address(flow.src) not in src or ipaddress.ip_address(flow.dst) not in dst:
            continue
        if dport is not None and dport != flow.dport:
            continue
        return action, line
    return "deny", "(implicit deny)"
