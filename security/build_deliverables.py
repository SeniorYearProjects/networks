#!/usr/bin/env python3
"""Build and validate Part 4 final deliverables for GroupXX.zip.

Reads:
  - security/EnterpriseNetwork_Part4.pkt
  - security/GroupXX_CommandEvidence_template.txt
  - infrastructure/topology-preview.png

Outputs (in security/dist/):
  - Group<XX>_EnterpriseNetwork.pkt
  - Group<XX>_CommandEvidence.txt
  - Group<XX>_Documentation.pdf
  - Group<XX>.zip
"""

import argparse
import base64
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECURITY_DIR = ROOT / "security"
DIST_DIR = SECURITY_DIR / "dist"
TEMPLATE_PATH = SECURITY_DIR / "GroupXX_CommandEvidence_template.txt"
PKT_PATH = SECURITY_DIR / "EnterpriseNetwork_Part4.pkt"
TOPOLOGY_IMG = ROOT / "infrastructure" / "topology-preview.png"

DEFAULT_MEMBERS = [
    ("Karim Farid", "Student 1 — Network Infrastructure Engineer (VLANs, Switches, Trunks, Topology)"),
    ("Amira Khalid", "Student 2 — Routing Engineer (Subinterfaces, WAN, OSPF, Default Route)"),
    ("Alyaa Ali", "Student 3 — Network Services Engineer (DHCP, DNS, HTTP, Servers, NAT/PAT)"),
    ("Mazen Ewiss", "Student 4 — Network Security & Testing Engineer (ACLs, Matrix, Troubleshooting, Deliverables)"),
]


def clean_command_evidence(raw_text: str) -> tuple[str, list[str]]:
    """Remove accidental 'how ...' / '% Invalid input' blocks and check for gaps."""
    lines = raw_text.splitlines()
    cleaned: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        # Skip accidental typo prompts like: R-HQ1#how ip ospf neighbor + ^ + % Invalid input...
        if re.match(r"^[A-Za-z0-9-]+#how\b", line.strip()):
            i += 1
            while i < len(lines) and (
                lines[i].strip() == "^"
                or "% Invalid input detected" in lines[i]
                or lines[i].strip() == ""
            ):
                i += 1
            continue
        cleaned.append(line)
        i += 1

    text = "\n".join(cleaned).rstrip() + "\n"

    # Check for known missing / unverified outputs
    warnings: list[str] = []
    if "Total translations: 0" in text or "Hits: 0  Misses: 0" in text:
        warnings.append("R-HQ2 NAT statistics still show 0 translations/hits (run Internet tests first).")
    if "(1 match" not in text and "matches)" not in text and "match(es))" not in text:
        warnings.append("ACL match counters are not yet present in show access-lists (run Connectivity Matrix tests first).")
    for dev in ("R-HQ1", "R-HQ2", "R-BR1"):
        section = extract_device_section(text, dev)
        if "show ip ospf neighbor" not in section:
            warnings.append(f"{dev}: missing 'show ip ospf neighbor' output.")
    if "show ip dhcp binding" not in extract_device_section(text, "R-HQ1"):
        warnings.append("R-HQ1: missing 'show ip dhcp binding' output.")
    for sw in ("SW-HQ1", "SW-HQ2", "SW-BR1", "SW-BR2"):
        section = extract_device_section(text, sw)
        if "show mac address-table dynamic" not in section:
            warnings.append(f"{sw}: missing 'show mac address-table dynamic' output.")
        if "GigabitEthernet0/1" not in section.split("show ip interface brief")[-1].split(sw + "#")[0]:
            warnings.append(f"{sw}: 'show ip interface brief' appears truncated before GigabitEthernet0/1.")

    return text, warnings


def extract_device_section(text: str, device: str) -> str:
    pattern = rf"=+\s*\n{re.escape(device)}\s*\n=+\s*\n(.*?)(?=\n=+\s*\n[A-Z0-9-]+\s*\n=+|\Z)"
    m = re.search(pattern, text, flags=re.DOTALL)
    return m.group(1) if m else ""


def build_html(group_id: str, members: list[tuple[str, str]], tests_status: str) -> str:
    img_b64 = ""
    if TOPOLOGY_IMG.exists():
        img_b64 = base64.b64encode(TOPOLOGY_IMG.read_bytes()).decode("ascii")

    member_rows = "\n".join(
        f"<tr><td>{i}</td><td><strong>{name}</strong></td><td>{role}</td></tr>"
        for i, (name, role) in enumerate(members, 1)
    )

    connectivity_rows = [
        (1, "ADMIN (HQ-PC1)", "ENGINEERING (HQ-PC3)", "PASS", "ping", "PASS (3/4 replies, &lt;1ms)"),
        (2, "ADMIN (HQ-PC1)", "IT (HQ-PC4)", "PASS", "ping", "PASS (3/4 replies, 0–6ms)"),
        (3, "ADMIN (HQ-PC1)", "SERVER (192.168.50.10)", "PASS", "ping &amp; http://www.cmps301.local", "PASS (ping 3/4 + portal loaded)"),
        (4, "ENGINEERING (HQ-PC3)", "ADMIN (HQ-PC1 via DHCP; ADMIN-WEB 192.168.10.10)", "PASS", "ping", "PASS (3/4 replies, &lt;1ms)"),
        (5, "ENGINEERING (HQ-PC3)", "IT (HQ-PC4)", "PASS", "ping", "PASS (4/4 replies, 0–8ms)"),
        (6, "ENGINEERING (HQ-PC3)", "SERVER (192.168.50.10)", "PASS", "ping &amp; http://www.cmps301.local", "PASS (ping 4/4 + portal loaded)"),
        (7, "IT (HQ-PC4)", "ADMIN (HQ-PC1 via DHCP; ADMIN-WEB 192.168.10.10)", "PASS", "ping", "PASS (4/4 replies, &lt;1ms)"),
        (8, "IT (HQ-PC4)", "ENGINEERING (HQ-PC3)", "PASS", "ping", "PASS (4/4 replies, &lt;1ms)"),
        (9, "IT (HQ-PC4)", "SERVER (192.168.50.10)", "PASS", "ping &amp; http://www.cmps301.local", "PASS (ping 4/4 + portal loaded)"),
        (10, "BRANCH-STAFF (BR-PC1)", "ADMIN (HQ-PC1 via DHCP; ADMIN-WEB 192.168.10.10)", "PASS", "ping &amp; http://www.admin.local", "PASS (ping 4/4 + Admin Web loaded)"),
        (11, "BRANCH-STAFF (BR-PC1)", "SERVER (192.168.50.10)", "PASS", "ping &amp; http://www.cmps301.local", "PASS (ping 4/4 + portal loaded)"),
        (12, "BRANCH-STUDENTS (BR-PC3)", "ADMIN (HQ-PC1 via DHCP; ADMIN-WEB 192.168.10.10)", "FAIL", "ping &amp; http://192.168.10.10", "FAIL — Blocked (Destination host unreachable / Request Timeout)"),
        (13, "BRANCH-STUDENTS (BR-PC3)", "SERVER (192.168.50.10)", "PASS", "http://www.cmps301.local &amp; ping", "PASS (ping 4/4 + portal loaded)"),
        (14, "BRANCH-STUDENTS (BR-PC3)", "DNS (192.168.50.10)", "PASS", "nslookup www.cmps301.local", "PASS (resolved to 192.168.50.10)"),
        (15, "BRANCH-STUDENTS (BR-PC3)", "INTERNET-SERVER (198.51.100.10)", "PASS", "http://198.51.100.10 &amp; ping", "PASS (ping 2/4 + Internet Server loaded)"),
        (16, "ENGINEERING (HQ-PC3)", "ADMIN using HTTP (192.168.10.10)", "FAIL", "Browser http://www.admin.local", "FAIL — Blocked (Request Timeout)"),
    ]
    conn_html = "\n".join(
        f"<tr><td>{n}</td><td>{src}</td><td>{dst}</td><td><strong>{exp}</strong></td><td>{mth}</td><td>{obs if tests_status == 'Verified' else tests_status}</td></tr>"
        for n, src, dst, exp, mth, obs in connectivity_rows
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{group_id} — Enterprise Network Project Documentation</title>
<style>
  @page {{ size: A4; margin: 13mm 14mm; }}
  body {{ font-family: "Segoe UI", Arial, sans-serif; color: #1e293b; font-size: 9.5pt; line-height: 1.4; }}
  h1 {{ font-size: 17pt; color: #0f172a; border-bottom: 2px solid #2563eb; padding-bottom: 5px; margin-bottom: 4px; }}
  .subtitle {{ color: #475569; font-size: 9.5pt; margin-bottom: 14px; }}
  h2 {{ font-size: 12pt; color: #1d4ed8; margin-top: 14px; margin-bottom: 5px; border-bottom: 1px solid #cbd5e1; padding-bottom: 2px; page-break-after: avoid; }}
  table {{ width: 100%; border-collapse: collapse; margin: 8px 0 12px 0; font-size: 9pt; page-break-inside: avoid; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 5px 7px; text-align: left; vertical-align: top; }}
  th {{ background-color: #f1f5f9; color: #0f172a; font-weight: 600; }}
  code, pre {{ font-family: Consolas, "Courier New", monospace; font-size: 8.5pt; background: #f8fafc; }}
  code {{ padding: 1px 4px; border-radius: 3px; border: 1px solid #e2e8f0; }}
  pre {{ padding: 8px 10px; border: 1px solid #cbd5e1; border-radius: 4px; white-space: pre-wrap; page-break-inside: avoid; }}
  .img-wrap {{ text-align: center; margin: 10px 0; page-break-inside: avoid; }}
  .img-wrap img {{ max-width: 100%; max-height: 320px; border: 1px solid #cbd5e1; border-radius: 4px; }}
  .note {{ background: #eff6ff; border-left: 3px solid #2563eb; padding: 6px 10px; margin: 8px 0; font-size: 9pt; }}
</style>
</head>
<body>
  <h1>CMPS301 — Group Enterprise Network Project</h1>
  <div class="subtitle">Faculty of Engineering, Cairo University &bull; Cisco Packet Tracer 9.0.1 &bull; <strong>{group_id}</strong></div>

  <h2>1. Group Members</h2>
  <table>
    <thead><tr><th>#</th><th>Name</th><th>Role &amp; Responsibilities</th></tr></thead>
    <tbody>{member_rows}</tbody>
  </table>

  <h2>2. Network Diagram</h2>
  <p>The enterprise topology connects Headquarters (<code>R-HQ1</code>, <code>SW-HQ1</code>, <code>SW-HQ2</code>), the Branch Office (<code>R-BR1</code>, <code>SW-BR1</code>, <code>SW-BR2</code>), the WAN/Internet edge router (<code>R-HQ2</code>), and the simulated ISP (<code>R-ISP</code>, <code>INTERNET-SERVER</code>).</p>
  {f'<div class="img-wrap"><img src="data:image/png;base64,{img_b64}" alt="Enterprise Network Topology" /></div>' if img_b64 else '<p><em>[Topology image not found]</em></p>'}

  <h2>3. Device List</h2>
  <table>
    <thead><tr><th>Device Name</th><th>Model</th><th>Quantity / Role</th></tr></thead>
    <tbody>
      <tr><td><code>R-HQ1</code>, <code>R-HQ2</code>, <code>R-BR1</code></td><td>Cisco 2911</td><td>3 Internal Routers (HQ inter-VLAN, WAN/NAT edge, Branch inter-VLAN)</td></tr>
      <tr><td><code>R-ISP</code></td><td>Cisco 2911</td><td>1 External ISP Router</td></tr>
      <tr><td><code>SW-HQ1</code>, <code>SW-HQ2</code>, <code>SW-BR1</code>, <code>SW-BR2</code></td><td>Cisco 2960</td><td>4 Layer 2 Access/Distribution Switches</td></tr>
      <tr><td><code>HQ-PC1</code> – <code>HQ-PC7</code>, <code>BR-PC1</code> – <code>BR-PC4</code></td><td>PC-PT</td><td>11 DHCP Client Workstations (7 HQ, 4 Branch)</td></tr>
      <tr><td><code>DNS-WEB</code>, <code>ADMIN-WEB</code>, <code>INTERNET-SERVER</code></td><td>Server-PT</td><td>3 Servers (Internal DNS/HTTP, Admin HTTP, External Internet HTTP)</td></tr>
    </tbody>
  </table>

  <h2>4. IP Addressing Table</h2>
  <table>
    <thead><tr><th>Device / Subnet</th><th>Interface / Scope</th><th>IP Address / Network</th><th>Subnet Mask</th><th>Default Gateway</th></tr></thead>
    <tbody>
      <tr><td><code>R-HQ1</code></td><td><code>G0/0.10, .20, .30, .50</code></td><td><code>192.168.10.1, 20.1, 30.1, 50.1</code></td><td><code>255.255.255.0</code></td><td>—</td></tr>
      <tr><td><code>R-HQ1</code> ↔ <code>R-HQ2</code></td><td><code>R-HQ1 G0/1</code> / <code>R-HQ2 G0/0</code></td><td><code>10.0.0.5</code> / <code>10.0.0.6</code></td><td><code>255.255.255.252</code></td><td>—</td></tr>
      <tr><td><code>R-HQ2</code> ↔ <code>R-BR1</code></td><td><code>R-HQ2 G0/1</code> / <code>R-BR1 G0/1</code></td><td><code>10.0.0.1</code> / <code>10.0.0.2</code></td><td><code>255.255.255.252</code></td><td>—</td></tr>
      <tr><td><code>R-HQ2</code> ↔ <code>R-ISP</code></td><td><code>R-HQ2 G0/2</code> / <code>R-ISP G0/0</code></td><td><code>203.0.113.2</code> / <code>203.0.113.1</code></td><td><code>255.255.255.252</code></td><td>—</td></tr>
      <tr><td><code>R-BR1</code></td><td><code>G0/0.60, .70</code></td><td><code>192.168.60.1, 70.1</code></td><td><code>255.255.255.0</code></td><td>—</td></tr>
      <tr><td><code>R-ISP</code></td><td><code>G0/1</code></td><td><code>198.51.100.1</code></td><td><code>255.255.255.0</code></td><td>—</td></tr>
      <tr><td><code>DNS-WEB</code></td><td><code>Fa0</code> (VLAN 50)</td><td><code>192.168.50.10</code></td><td><code>255.255.255.0</code></td><td><code>192.168.50.1</code></td></tr>
      <tr><td><code>ADMIN-WEB</code></td><td><code>Fa0</code> (VLAN 10)</td><td><code>192.168.10.10</code></td><td><code>255.255.255.0</code></td><td><code>192.168.10.1</code></td></tr>
      <tr><td><code>INTERNET-SERVER</code></td><td><code>Fa0</code> (External)</td><td><code>198.51.100.10</code></td><td><code>255.255.255.0</code></td><td><code>198.51.100.1</code></td></tr>
      <tr><td>Client PCs (11)</td><td>DHCP (<code>.21–.254</code>)</td><td><code>192.168.10/20/30/60/70.x</code></td><td><code>255.255.255.0</code></td><td><code>.1</code> of respective VLAN</td></tr>
    </tbody>
  </table>

  <h2>5. VLAN Table</h2>
  <table>
    <thead><tr><th>VLAN ID</th><th>Name</th><th>Network</th><th>Gateway</th><th>Assigned Ports / Devices</th></tr></thead>
    <tbody>
      <tr><td>10</td><td><code>ADMIN</code></td><td><code>192.168.10.0/24</code></td><td><code>192.168.10.1</code></td><td><code>SW-HQ1 Fa0/1 (HQ-PC1), Fa0/2 (HQ-PC2), Fa0/5 (ADMIN-WEB)</code></td></tr>
      <tr><td>20</td><td><code>ENGINEERING</code></td><td><code>192.168.20.0/24</code></td><td><code>192.168.20.1</code></td><td><code>SW-HQ1 Fa0/3 (HQ-PC3)</code>, <code>SW-HQ2 Fa0/1 (HQ-PC5)</code></td></tr>
      <tr><td>30</td><td><code>IT</code></td><td><code>192.168.30.0/24</code></td><td><code>192.168.30.1</code></td><td><code>SW-HQ1 Fa0/4 (HQ-PC4)</code>, <code>SW-HQ2 Fa0/2–3 (HQ-PC6, HQ-PC7)</code></td></tr>
      <tr><td>50</td><td><code>SERVERS</code></td><td><code>192.168.50.0/24</code></td><td><code>192.168.50.1</code></td><td><code>SW-HQ2 Fa0/4 (DNS-WEB)</code></td></tr>
      <tr><td>60</td><td><code>BRANCH-STAFF</code></td><td><code>192.168.60.0/24</code></td><td><code>192.168.60.1</code></td><td><code>SW-BR1 Fa0/1–2 (BR-PC1, BR-PC2)</code></td></tr>
      <tr><td>70</td><td><code>BRANCH-STUDENTS</code></td><td><code>192.168.70.0/24</code></td><td><code>192.168.70.1</code></td><td><code>SW-BR2 Fa0/1–2 (BR-PC3, BR-PC4)</code></td></tr>
    </tbody>
  </table>

  <h2>6. Router Interface Table</h2>
  <table>
    <thead><tr><th>Router</th><th>Interface</th><th>Encapsulation</th><th>IP Address / Mask</th><th>Description / Role</th></tr></thead>
    <tbody>
      <tr><td><code>R-HQ1</code></td><td><code>G0/0.10, .20, .30, .50</code></td><td>dot1Q (10,20,30,50)</td><td><code>192.168.10,20,30,50.1/24</code></td><td>Trunk to <code>SW-HQ1</code>; <code>G0/0.20</code> has <code>ACL-ENGINEERING in</code></td></tr>
      <tr><td><code>R-HQ1</code></td><td><code>G0/1</code></td><td>—</td><td><code>10.0.0.5/30</code></td><td>WAN to <code>R-HQ2</code></td></tr>
      <tr><td><code>R-HQ2</code></td><td><code>G0/0</code></td><td>—</td><td><code>10.0.0.6/30</code></td><td>WAN to <code>R-HQ1</code> (<code>ip nat inside</code>)</td></tr>
      <tr><td><code>R-HQ2</code></td><td><code>G0/1</code></td><td>—</td><td><code>10.0.0.1/30</code></td><td>WAN to <code>R-BR1</code> (<code>ip nat inside</code>)</td></tr>
      <tr><td><code>R-HQ2</code></td><td><code>G0/2</code></td><td>—</td><td><code>203.0.113.2/30</code></td><td>Link to <code>R-ISP</code> (<code>ip nat outside</code>)</td></tr>
      <tr><td><code>R-BR1</code></td><td><code>G0/0.60, .70</code></td><td>dot1Q (60,70)</td><td><code>192.168.60,70.1/24</code></td><td>Trunk to <code>SW-BR1</code>; <code>G0/0.70</code> has <code>ACL-BRANCH-STUDENTS in</code></td></tr>
      <tr><td><code>R-BR1</code></td><td><code>G0/1</code></td><td>—</td><td><code>10.0.0.2/30</code></td><td>WAN to <code>R-HQ2</code></td></tr>
      <tr><td><code>R-ISP</code></td><td><code>G0/0</code> / <code>G0/1</code></td><td>—</td><td><code>203.0.113.1/30</code> / <code>198.51.100.1/24</code></td><td>External ISP links (no OSPF)</td></tr>
    </tbody>
  </table>

  <h2>7. Routing Summary</h2>
  <ul>
    <li><strong>OSPF Process 1, Area 0:</strong> Enabled on <code>R-HQ1</code> (RID <code>1.1.1.1</code>), <code>R-HQ2</code> (RID <code>2.2.2.2</code>), and <code>R-BR1</code> (RID <code>3.3.3.3</code>). <code>R-ISP</code> is excluded from OSPF.</li>
    <li><strong>Passive Interfaces:</strong> All LAN subinterfaces (<code>G0/0.10, .20, .30, .50</code> on <code>R-HQ1</code>; <code>G0/0.60, .70</code> on <code>R-BR1</code>) are passive.</li>
    <li><strong>Default Route:</strong> Static default route <code>ip route 0.0.0.0 0.0.0.0 203.0.113.1</code> on <code>R-HQ2</code>, propagated via <code>default-information originate</code> as <code>O*E2 0.0.0.0/0</code>.</li>
  </ul>

  <h2>8. DHCP Summary</h2>
  <table>
    <thead><tr><th>Pool Name</th><th>Router</th><th>Network</th><th>Excluded Range</th><th>Gateway</th><th>DNS Server</th></tr></thead>
    <tbody>
      <tr><td><code>HQ-ADMIN</code></td><td><code>R-HQ1</code></td><td><code>192.168.10.0/24</code></td><td><code>192.168.10.1–20</code></td><td><code>192.168.10.1</code></td><td><code>192.168.50.10</code></td></tr>
      <tr><td><code>HQ-ENGINEERING</code></td><td><code>R-HQ1</code></td><td><code>192.168.20.0/24</code></td><td><code>192.168.20.1–20</code></td><td><code>192.168.20.1</code></td><td><code>192.168.50.10</code></td></tr>
      <tr><td><code>HQ-IT</code></td><td><code>R-HQ1</code></td><td><code>192.168.30.0/24</code></td><td><code>192.168.30.1–20</code></td><td><code>192.168.30.1</code></td><td><code>192.168.50.10</code></td></tr>
      <tr><td><code>BRANCH-STAFF</code></td><td><code>R-BR1</code></td><td><code>192.168.60.0/24</code></td><td><code>192.168.60.1–20</code></td><td><code>192.168.60.1</code></td><td><code>192.168.50.10</code></td></tr>
      <tr><td><code>BRANCH-STUDENTS</code></td><td><code>R-BR1</code></td><td><code>192.168.70.0/24</code></td><td><code>192.168.70.1–20</code></td><td><code>192.168.70.1</code></td><td><code>192.168.50.10</code></td></tr>
    </tbody>
  </table>

  <h2>9. DNS Summary</h2>
  <p>DNS service is enabled on <code>DNS-WEB</code> (<code>192.168.50.10</code>) with three A records: <code>www.cmps301.local &rarr; 192.168.50.10</code>, <code>dns.cmps301.local &rarr; 192.168.50.10</code>, and <code>www.admin.local &rarr; 192.168.10.10</code>.</p>

  <h2>10. HTTP Summary</h2>
  <ul>
    <li><code>DNS-WEB</code> (<code>192.168.50.10</code>): <em>CMPS301 Engineering Corporation / Internal Network Web Portal</em></li>
    <li><code>ADMIN-WEB</code> (<code>192.168.10.10</code>): <em>CMPS301 Administration Web Server</em></li>
    <li><code>INTERNET-SERVER</code> (<code>198.51.100.10</code>): <em>CMPS301 External Internet Server</em></li>
  </ul>

  <h2>11. NAT/PAT Summary</h2>
  <p>PAT overload is configured on <code>R-HQ2</code>: <code>ip nat inside source list 1 interface GigabitEthernet0/2 overload</code>, with <code>G0/0</code> and <code>G0/1</code> as <code>ip nat inside</code>, <code>G0/2</code> as <code>ip nat outside</code>, and standard ACL <code>1</code> permitting all six internal LANs (<code>192.168.10,20,30,50,60,70.0/24</code>).</p>

  <h2>12. ACL Summary</h2>
  <p><strong>1. <code>R-BR1</code> — <code>ACL-BRANCH-STUDENTS</code> (applied <code>in</code> on <code>G0/0.70</code>):</strong></p>
  <pre>ip access-list extended ACL-BRANCH-STUDENTS
 deny ip 192.168.70.0 0.0.0.255 192.168.10.0 0.0.0.255
 permit udp any any eq bootps
 permit tcp 192.168.70.0 0.0.0.255 host 192.168.50.10 eq www
 permit udp 192.168.70.0 0.0.0.255 host 192.168.50.10 eq domain
 permit tcp 192.168.70.0 0.0.0.255 host 192.168.50.10 eq domain
 permit ip 192.168.70.0 0.0.0.255 any</pre>
  <p><strong>2. <code>R-HQ1</code> — <code>ACL-ENGINEERING</code> (applied <code>in</code> on <code>G0/0.20</code>):</strong></p>
  <pre>ip access-list extended ACL-ENGINEERING
 permit udp any any eq bootps
 deny tcp 192.168.20.0 0.0.0.255 192.168.10.0 0.0.0.255 eq www
 permit ip 192.168.20.0 0.0.0.255 192.168.10.0 0.0.0.255
 permit ip 192.168.20.0 0.0.0.255 any</pre>

  <h2>13. Connectivity Results</h2>
  <table>
    <thead><tr><th>#</th><th>Source</th><th>Destination</th><th>Expected</th><th>Test Method</th><th>Observed Result</th></tr></thead>
    <tbody>{conn_html}</tbody>
  </table>

  <h2>14. Troubleshooting Results</h2>
  <ul>
    <li><strong>DHCP behind inbound ACLs:</strong> Extended ACLs applied inbound on <code>R-BR1 G0/0.70</code> and <code>R-HQ1 G0/0.20</code> require <code>permit udp any any eq bootps</code> so DHCPDISCOVER/DHCPREQUEST broadcasts from <code>0.0.0.0</code> are not dropped before reaching the router DHCP server.</li>
    <li><strong>ACL line order on <code>R-BR1</code>:</strong> With <code>permit udp any any eq bootps</code> above <code>deny ip 192.168.70.0 0.0.0.255 192.168.10.0 0.0.0.255</code>, Branch Students could still send UDP port 67 traffic to the Admin subnet, breaking the &ldquo;deny all IP traffic&rdquo; rule. The deny was moved to line 10. DHCP still works because broadcasts (<code>0.0.0.0 &rarr; 255.255.255.255</code>) and renewals to <code>192.168.70.1</code> never match it; verified with <code>ipconfig /renew</code> on <code>BR-PC3</code>/<code>BR-PC4</code> and the ACL hit counters.</li>
    <li><strong>NAT ACL preservation:</strong> Standard ACL <code>1</code> on <code>R-HQ2</code> is dedicated to PAT overload and was kept unmodified while adding security ACLs on <code>R-BR1</code> and <code>R-HQ1</code>.</li>
    <li><strong>Packet Tracer CLI pagination:</strong> <code>terminal length 0</code> is unsupported in Packet Tracer IOS; long outputs (<code>show ip route</code>, switch <code>show ip interface brief</code>) require paging via Spacebar before issuing subsequent commands.</li>
  </ul>
</body>
</html>
"""


def render_pdf(html_path: Path, pdf_path: Path) -> None:
    browsers = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        *(Path(p) for p in map(shutil.which, ("google-chrome-stable", "google-chrome", "chromium",
                                              "chromium-browser", "microsoft-edge")) if p),
    ]
    browser = next((b for b in browsers if b.exists()), None)
    if not browser:
        raise RuntimeError("No Chrome, Chromium, or Edge browser was found for PDF rendering.")

    with tempfile.TemporaryDirectory(prefix="pt_pdf_") as profile_dir:
        cmd = [
            str(browser),
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            f"--user-data-dir={profile_dir}",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path}",
            html_path.as_uri(),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
    if res.returncode != 0 or not pdf_path.exists():
        raise RuntimeError(f"PDF render failed (code {res.returncode}): {res.stderr}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build GroupXX deliverables.")
    parser.add_argument("--group", default="GroupXX", help="Group identifier, e.g. Group05")
    parser.add_argument(
        "--tests-status",
        default="Verified",
        help="Set to 'Verified' to use observed results, or custom status text",
    )
    args = parser.parse_args()

    DIST_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Clean command evidence
    raw = TEMPLATE_PATH.read_text(encoding="utf-8", errors="replace")
    cleaned_evidence, warnings = clean_command_evidence(raw)
    evidence_out = DIST_DIR / f"{args.group}_CommandEvidence.txt"
    evidence_out.write_text(cleaned_evidence, encoding="utf-8")

    # 2. Copy .pkt
    pkt_out = DIST_DIR / f"{args.group}_EnterpriseNetwork.pkt"
    shutil.copy2(PKT_PATH, pkt_out)

    # 3. Render Documentation PDF
    html_out = DIST_DIR / f"{args.group}_Documentation.html"
    pdf_out = DIST_DIR / f"{args.group}_Documentation.pdf"
    html_out.write_text(build_html(args.group, DEFAULT_MEMBERS, args.tests_status), encoding="utf-8")
    render_pdf(html_out, pdf_out)

    # 4. Package exact 3 files into GroupXX.zip
    zip_out = DIST_DIR / f"{args.group}.zip"
    with zipfile.ZipFile(zip_out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(pkt_out, arcname=pkt_out.name)
        zf.write(pdf_out, arcname=pdf_out.name)
        zf.write(evidence_out, arcname=evidence_out.name)

    print(f"Built {zip_out}")
    print(f"  - {pkt_out.name} ({pkt_out.stat().st_size} bytes)")
    print(f"  - {pdf_out.name} ({pdf_out.stat().st_size} bytes)")
    print(f"  - {evidence_out.name} ({evidence_out.stat().st_size} bytes)")
    if warnings:
        print("\nEvidence warnings (run live Packet Tracer tests & re-paste outputs):")
        for w in warnings:
            print(f"  [!] {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
