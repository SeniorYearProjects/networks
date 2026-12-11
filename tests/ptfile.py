"""Read Cisco Packet Tracer .pkt files without opening Packet Tracer.

Decryption follows the published file format (see github.com/mircodz/pka2xml):
reverse+XOR obfuscation, Twofish-EAX with a fixed key, XOR, then qCompress.
"""

import importlib.util
import ipaddress
import re
import sys
import types
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

if "imp" not in sys.modules:  # the twofish package still imports the removed imp module
    _imp = types.ModuleType("imp")
    _imp.find_module = lambda name: (None, importlib.util.find_spec(name).origin, None)
    sys.modules["imp"] = _imp

from twofish import Twofish  # noqa: E402

KEY = bytes([0x89] * 16)
IV = bytes([0x10] * 16)


def _xor(a, b):
    return bytes(x ^ y for x, y in zip(a, b))


def _dbl(block):
    n = int.from_bytes(block, "big") << 1
    if n >> 128:
        n = (n & ((1 << 128) - 1)) ^ 0x87
    return n.to_bytes(16, "big")


def _cmac(cipher, msg):
    k1 = _dbl(cipher.encrypt(bytes(16)))
    k2 = _dbl(k1)
    blocks = [msg[i:i + 16] for i in range(0, len(msg), 16)] or [b""]
    last = blocks[-1]
    blocks[-1] = _xor(last, k1) if len(last) == 16 else _xor(last + b"\x80" + bytes(15 - len(last)), k2)
    state = bytes(16)
    for b in blocks:
        state = cipher.encrypt(_xor(state, b))
    return state


def _omac(cipher, t, msg):
    return _cmac(cipher, bytes(15) + bytes([t]) + msg)


def decrypt(raw: bytes) -> bytes:
    n = len(raw)
    stage1 = bytes(raw[n - 1 - i] ^ ((n - i * n) & 0xFF) for i in range(n))
    cipher = Twofish(KEY)
    body, tag = stage1[:-16], stage1[-16:]
    nonce = _omac(cipher, 0, IV)
    if _xor(_xor(nonce, _omac(cipher, 1, b"")), _omac(cipher, 2, body)) != tag:
        raise ValueError("EAX authentication tag mismatch: not a valid .pkt file")
    counter = int.from_bytes(nonce, "big")
    plain = bytearray()
    for i in range(0, len(body), 16):
        plain += _xor(body[i:i + 16], cipher.encrypt(counter.to_bytes(16, "big")))
        counter = (counter + 1) & ((1 << 128) - 1)
    m = len(plain)
    stage3 = bytes(plain[i] ^ ((m - i) & 0xFF) for i in range(m))
    xml = zlib.decompress(stage3[4:])
    if len(xml) != int.from_bytes(stage3[:4], "big"):
        raise ValueError("decompressed size mismatch")
    return xml


def short_port(name: str) -> str:
    return name.replace("GigabitEthernet", "G").replace("FastEthernet", "Fa")


def norm_mac(mac: str) -> str:
    return re.sub(r"[^0-9a-f]", "", mac.lower())


@dataclass
class Port:
    type: str
    mac: str
    ip: str
    mask: str
    gateway: str
    dns: str
    dhcp: bool


@dataclass
class Server:
    dns_enabled: bool
    http_enabled: bool
    dhcp_enabled: bool
    dns_records: list
    pages: dict


@dataclass
class Device:
    name: str
    kind: str
    model: str
    running: list = field(default_factory=list)
    startup: list = field(default_factory=list)
    ports: dict = field(default_factory=dict)
    vlans: dict = field(default_factory=dict)
    gateway: str = ""
    dns: str = ""
    server: Server | None = None

    @property
    def nic(self) -> Port | None:
        """The wired NIC of a PC or server."""
        return next((p for p in self.ports.values() if p.type == "eCopperFastEthernet"), None)


class PktFile:
    def __init__(self, path):
        self.path = Path(path)
        self.xml_bytes = decrypt(self.path.read_bytes())
        self.root = ET.fromstring(self.xml_bytes)

    @cached_property
    def version(self) -> str:
        return self.root.findtext("VERSION")

    @cached_property
    def devices(self) -> dict:
        out = {}
        for dev in self.root.find("NETWORK").find("DEVICES").findall("DEVICE"):
            eng = dev.find("ENGINE")
            t = eng.find("TYPE")
            d = Device(name=eng.findtext("NAME"), kind=t.text, model=t.get("model"))
            for tag, attr in (("RUNNINGCONFIG", "running"), ("STARTUPCONFIG", "startup")):
                node = eng.find(tag)
                if node is not None:
                    setattr(d, attr, [ln.text or "" for ln in node.findall("LINE")])
            for p in eng.iter("PORT"):
                mac = p.findtext("MACADDRESS")
                if not mac:
                    continue
                port = Port(
                    type=p.findtext("TYPE") or "",
                    mac=mac,
                    ip=p.findtext("IP") or "",
                    mask=p.findtext("SUBNET") or "",
                    gateway=p.findtext("PORT_GATEWAY") or "",
                    dns=p.findtext("PORT_DNS") or "",
                    dhcp=(p.findtext("PORT_DHCP_ENABLE") == "true"),
                )
                d.ports[mac] = port
            vl = eng.find("VLANS")
            if vl is not None:
                d.vlans = {int(v.get("number")): v.get("name") for v in vl.findall("VLAN")}
            d.gateway = eng.findtext("GATEWAY") or ""
            dc = eng.find("DNS_CLIENT")
            d.dns = (dc.findtext(".//SERVER_IP") if dc is not None else "") or ""
            if t.text == "Server":
                d.server = self._server(eng)
            out[d.name] = d
        return out

    @staticmethod
    def _server(eng) -> Server:
        def enabled(tag):
            node = eng.find(tag)
            return node is not None and node.findtext("ENABLED") in ("1", "true")

        records = []
        dns = eng.find("DNS_SERVER")
        if dns is not None:
            for rr in dns.iter("RESOURCE-RECORD"):
                records.append((rr.findtext("NAME"), rr.findtext("TYPE"), rr.findtext("IPADDRESS")))
        pages = {}
        for el in eng.iter():
            if el.tag == "TEXT" and el.text and "<" in el.text:
                text = " ".join(re.sub(r"<[^>]+>", " ", el.text).split())
                pages.setdefault(text, el.text)
        dhcp = eng.find("DHCP_SERVERS")
        dhcp_on = dhcp is not None and any(e.text in ("1", "true") for e in dhcp.iter("ENABLED"))
        return Server(enabled("DNS_SERVER"), enabled("HTTP_SERVER"), dhcp_on, records, pages)

    @cached_property
    def links(self) -> set:
        """Set of frozenset({(device, short_port), (device, short_port)}) plus cable types."""
        net = self.root.find("NETWORK")
        ids = {d.find("ENGINE").findtext("SAVE_REF_ID"): d.find("ENGINE").findtext("NAME")
               for d in net.find("DEVICES").findall("DEVICE")}
        out = set()
        for link in net.find("LINKS").findall("LINK"):
            c = link.find("CABLE")
            ports = [p.text for p in c.findall("PORT")]
            a, b = ids[c.findtext("FROM")], ids[c.findtext("TO")]
            out.add((frozenset([(a, short_port(ports[0])), (b, short_port(ports[1]))]), c.findtext("TYPE")))
        return out

    def neighbor(self, device: str, port: str) -> str | None:
        for pair, _ in self.links:
            ends = dict(pair)
            if ends.get(device) == port and len(ends) == 2:
                return next(n for n in ends if n != device)
        return None

    def mac_owner(self) -> dict:
        """normalized MAC -> device name"""
        out = {}
        for d in self.devices.values():
            for mac in d.ports:
                out[norm_mac(mac)] = d.name
        return out


# --- IOS running-config helpers -------------------------------------------------

def interfaces(config_lines) -> dict:
    """interface name -> list of sub-command lines (stripped)."""
    out, cur = {}, None
    for ln in config_lines:
        if ln.startswith("interface "):
            cur = ln.split(None, 1)[1].strip()
            out[cur] = []
        elif cur and ln.startswith(" "):
            out[cur].append(ln.strip())
        elif not ln.startswith(" "):
            cur = None
    return out


def blocks(config_lines, header_re) -> dict:
    """Top-level blocks whose header matches header_re -> sub-lines."""
    out, cur = {}, None
    for ln in config_lines:
        if re.match(header_re, ln):
            cur = ln.strip()
            out[cur] = []
        elif cur and ln.startswith(" "):
            out[cur].append(ln.strip())
        elif not ln.startswith(" "):
            cur = None
    return out


def in_net(ip: str, net: str) -> bool:
    return ipaddress.ip_address(ip) in ipaddress.ip_network(net, strict=False)
