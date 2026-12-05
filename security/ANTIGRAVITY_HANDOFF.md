# Antigravity Session Context Handoff (Part 4 — Security, Testing & Deliverables)

> **Note for submission:** This file is only for transferring AI assistant context to your Windows PC. Do **not** include it in the final `GroupXX.zip` submission.

## 1. Project & Role Overview

- **Repo:** `https://github.com/SeniorYearProjects/networks.git` (active branch: `part4`)
- **Course:** Computer Networks (CMPS301) — Faculty of Engineering, Cairo University
- **Software:** Cisco Packet Tracer 9.0 / 9.0.1 (Windows PC)
- **Assignment Spec:** `Group Enterprise Network Project.pdf` (in repo root)
- **User's Role:** Mazen Ewiss — **Member 4 (Network Security and Testing Engineer)**
  - Responsibilities: ACLs (Section 22), 16-test Connectivity Matrix (Section 23), troubleshooting/verification, and final group deliverables (Section 24).

## 2. Current State of the Repo (Verified on `part4`)

- **Part 1 (`infrastructure/EnterpriseNetwork_Part1.pkt`):** Switches (`SW-HQ1`, `SW-HQ2`, `SW-BR1`, `SW-BR2`), VLANs `10` (ADMIN), `20` (ENGINEERING), `30` (IT), `50` (SERVERS), `60` (BRANCH-STAFF), `70` (BRANCH-STUDENTS), access ports, trunks (`10,20,30,50` at HQ; `60,70` at Branch).
- **Part 2 (`routing/EnterpriseNetwork_Part2.pkt`):** Router-on-a-stick subinterfaces on `R-HQ1` (`G0/0.10, .20, .30, .50`) and `R-BR1` (`G0/0.60, .70`), WAN links (`10.0.0.4/30`, `10.0.0.0/30`, `203.0.113.0/30`), OSPF process `1` area `0` (router IDs `1.1.1.1`, `2.2.2.2`, `3.3.3.3`; `R-ISP` excluded), default route on `R-HQ2` via `203.0.113.1` with `default-information originate`.
- **Part 3 (`services/EnterpriseNetwork_Part3.pkt`):**
  - DHCP pools on `R-HQ1` (`HQ-ADMIN`, `HQ-ENGINEERING`, `HQ-IT`) and `R-BR1` (`BRANCH-STAFF`, `BRANCH-STUDENTS`), excluding `.1–.20`, DNS `192.168.50.10`.
  - Servers: `DNS-WEB` (`192.168.50.10`, DNS + HTTP), `ADMIN-WEB` (`192.168.10.10`, HTTP), `INTERNET-SERVER` (`198.51.100.10`, HTTP).
  - NAT/PAT overload on `R-HQ2` (`G0/0`, `G0/1` inside; `G0/2` outside) using standard ACL `1` (do **not** modify ACL `1`).
- **Part 4 (`security/EnterpriseNetwork_Part4.pkt` — already saved with ACLs!):**
  - **`R-BR1`**: Extended ACL `ACL-BRANCH-STUDENTS` applied `in` on `GigabitEthernet0/0.70`:
    1. `permit udp any any eq bootps` *(required so VLAN 70 DHCP works)*
    2. `deny ip 192.168.70.0 0.0.0.255 192.168.10.0 0.0.0.255` *(Req 1)*
    3. `permit tcp 192.168.70.0 0.0.0.255 host 192.168.50.10 eq www` *(Req 2)*
    4. `permit udp 192.168.70.0 0.0.0.255 host 192.168.50.10 eq domain` *(Req 3)*
    5. `permit tcp 192.168.70.0 0.0.0.255 host 192.168.50.10 eq domain` *(Req 3)*
    6. `permit ip 192.168.70.0 0.0.0.255 any` *(Internet + ping to SERVER)*
  - **`R-HQ1`**: Extended ACL `ACL-ENGINEERING` applied `in` on `GigabitEthernet0/0.20`:
    1. `permit udp any any eq bootps` *(required so VLAN 20 DHCP works)*
    2. `deny tcp 192.168.20.0 0.0.0.255 192.168.10.0 0.0.0.255 eq www` *(Req 5)*
    3. `permit ip 192.168.20.0 0.0.0.255 192.168.10.0 0.0.0.255` *(Req 4)*
    4. `permit ip 192.168.20.0 0.0.0.255 any`

## 3. Exact Gaps Remaining in `security/GroupXX_CommandEvidence_template.txt`

The file currently contains real outputs from Packet Tracer (`R-ISP` is 100% complete), **except**:

1. **Tests haven't been reflected in counters yet:**
   - `R-HQ2` `show ip nat statistics` shows `Total translations: 0` / `Hits: 0`.
   - `R-HQ1` & `R-BR1` `show access-lists` show no `(X matches)` counters yet.
   - User needs to run `ipconfig /release` + `ipconfig /renew` on `HQ-PC3` and `BR-PC3`, plus all **16 tests** in `security/README.md` (including `http://www.cmps301.local`, `http://www.admin.local`, `http://198.51.100.10`, and `nslookup www.cmps301.local`), then re-save `EnterpriseNetwork_Part4.pkt`.

2. **Specific commands cut off by `--More--`** *(Note: `terminal length 0` is NOT supported in Packet Tracer CLI; commands must be run one-by-one with Spacebar pressed through `--More--`)*:
   - **`R-HQ1`**: `show ip route` (truncated before `192.168.50.0`, `60.0`, `70.0`, `O*E2 0.0.0.0/0`), `show ip ospf neighbor`, `show ip dhcp binding`, `show access-lists` *(after tests)*.
   - **`R-HQ2`**: `show ip route` (truncated before `S* 0.0.0.0/0`), `show ip ospf neighbor`, `show ip nat translations` *(after tests)*, `show ip nat statistics` *(after tests)*.
   - **`R-BR1`**: `show ip route` (truncated before `O*E2 0.0.0.0/0`), `show ip ospf neighbor`, `show access-lists` *(after tests)*.
   - **`SW-HQ1`, `SW-HQ2`, `SW-BR1`, `SW-BR2`**: `show ip interface brief` (truncated at `FastEthernet0/21`, missing `Gig0/1` & `Gig0/2`) and `show mac address-table dynamic` (eaten by `--More--` -> `how mac...`; re-run after traffic tests so client MACs are learned).

## 4. Final Deliverables Required (`GroupXX.zip`, Section 24 of PDF)

Must contain **exactly 3 files** (no fabricated outputs — Evidence Rules on page 18 strictly forbid fabricated outputs):
1. `GroupXX_EnterpriseNetwork.pkt` (renamed copy of tested/saved `security/EnterpriseNetwork_Part4.pkt`)
2. `GroupXX_CommandEvidence.txt` (cleaned version of `GroupXX_CommandEvidence_template.txt` with all missing outputs filled in and `% Invalid input` lines removed)
3. `GroupXX_Documentation.pdf` containing all **14 required sections** (page 17 of PDF):
   1. Group members *(ask user for Group number & 4 member names)*
   2. Network diagram *(can reuse/update `infrastructure/topology-preview.png` or ask user for screenshot of final topology)*
   3. Device list
   4. IP addressing table
   5. VLAN table
   6. Router interface table
   7. Routing summary
   8. DHCP summary
   9. DNS summary
   10. HTTP summary
   11. NAT/PAT summary
   12. ACL summary
   13. Connectivity results *(16-row matrix from Section 23, verified by user)*
   14. Troubleshooting results

## 5. Instructions for the Next Assistant on Windows

1. Help the user run the 16 connectivity tests + `ipconfig /renew` in Packet Tracer 9.0/9.0.1 and capture the missing `show` outputs listed in Section 3 above (one command at a time, pressing Spacebar at `--More--`).
2. Clean up `security/GroupXX_CommandEvidence_template.txt` into `Group<XX>_CommandEvidence.txt` once the real outputs are provided.
3. Ask the user for their **Group number (`GroupXX`)**, **4 member names**, and **confirmed 16 test results** (plus any troubleshooting notes), then generate `Group<XX>_Documentation.pdf` with all 14 sections and package `Group<XX>.zip` with the exact 3 files.
