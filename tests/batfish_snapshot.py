"""Export a Packet Tracer project as a Batfish snapshot (IOS configs, hosts, layer-1 cabling)."""

import json
import shutil
from pathlib import Path

from ptfile import PktFile

NIC = "FastEthernet0"

# DHCP clients get the first leasable addresses of their VLAN, as the routers would hand out.
PC_IPS = {
    "HQ-PC1": ("192.168.10.21", "192.168.10.1"), "HQ-PC2": ("192.168.10.22", "192.168.10.1"),
    "HQ-PC3": ("192.168.20.21", "192.168.20.1"), "HQ-PC5": ("192.168.20.22", "192.168.20.1"),
    "HQ-PC4": ("192.168.30.21", "192.168.30.1"), "HQ-PC6": ("192.168.30.22", "192.168.30.1"),
    "HQ-PC7": ("192.168.30.23", "192.168.30.1"),
    "BR-PC1": ("192.168.60.21", "192.168.60.1"), "BR-PC2": ("192.168.60.22", "192.168.60.1"),
    "BR-PC3": ("192.168.70.21", "192.168.70.1"), "BR-PC4": ("192.168.70.22", "192.168.70.1"),
}


def long_port(dev, port):
    if dev.kind in ("Pc", "Server"):
        return NIC
    return port.replace("Fa", "FastEthernet").replace("G", "GigabitEthernet")


def build(pkt_path, out: Path) -> Path:
    pkt = PktFile(pkt_path)
    if out.exists():
        shutil.rmtree(out)
    (out / "configs").mkdir(parents=True)
    (out / "hosts").mkdir()
    (out / "batfish").mkdir()

    for name, d in pkt.devices.items():
        if d.kind in ("Router", "Switch"):
            (out / "configs" / f"{name}.cfg").write_text("\n".join(d.running) + "\n")
        elif d.kind in ("Pc", "Server"):
            if d.kind == "Pc":
                ip, gw = PC_IPS[name]
                prefix = f"{ip}/24"
            else:
                bits = sum(bin(int(o)).count("1") for o in d.nic.mask.split("."))
                prefix, gw = f"{d.nic.ip}/{bits}", d.gateway
            host = {"hostname": name, "hostInterfaces": {NIC: {"name": NIC, "prefix": prefix, "gateway": gw}}}
            (out / "hosts" / f"{name}.json").write_text(json.dumps(host, indent=2))

    edges = []
    for pair, _ in pkt.links:
        (a, pa), (b, pb) = sorted(pair)
        n1 = {"hostname": a, "interfaceName": long_port(pkt.devices[a], pa)}
        n2 = {"hostname": b, "interfaceName": long_port(pkt.devices[b], pb)}
        edges += [{"node1": n1, "node2": n2}, {"node1": n2, "node2": n1}]
    (out / "batfish" / "layer1_topology.json").write_text(json.dumps({"edges": edges}, indent=2))
    return out
