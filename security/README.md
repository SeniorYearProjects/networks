# Network Security & Testing Summary (Member 4)

Project file: `EnterpriseNetwork_Part4.pkt` (built on `../services/EnterpriseNetwork_Part3.pkt`).

## Summary of Changes

- **Branch Students ACL (`ACL-BRANCH-STUDENTS` on `R-BR1` `G0/0.70` inbound):**
  - Denies all IP traffic from `192.168.70.0/24` to Administration (`192.168.10.0/24`). This line must come first: if `permit udp any any eq bootps` is above it, students can still send UDP port 67 traffic to Admin.
  - Permits DHCP (`udp eq bootps`) so `BR-PC3` and `BR-PC4` continue to receive leases from `R-BR1`. DHCP broadcasts (`0.0.0.0` to `255.255.255.255`) and renewals to `192.168.70.1` never match the deny above.
  - Explicitly permits HTTP (`tcp eq 80`) and DNS (`udp/tcp eq 53`) to `DNS-WEB` (`192.168.50.10`).
  - Permits remaining non-Admin traffic (including Internet access to `198.51.100.10`).
- **Engineering ACL (`ACL-ENGINEERING` on `R-HQ1` `G0/0.20` inbound):**
  - Permits DHCP (`udp eq bootps`) so `HQ-PC3` and `HQ-PC5` continue to receive leases from `R-HQ1`.
  - Denies HTTP (`tcp eq 80`) from Engineering (`192.168.20.0/24`) to Administration (`192.168.10.0/24`).
  - Permits all other IP traffic to Administration (`192.168.10.0/24`) and all other destinations.

> Note: Standard ACL `1` on `R-HQ2` is reserved for NAT/PAT and must not be modified.

## Configuration Commands

### `R-BR1` — Branch Students Security Policy

```text
enable
configure terminal
no ip access-list extended ACL-BRANCH-STUDENTS
ip access-list extended ACL-BRANCH-STUDENTS
 deny ip 192.168.70.0 0.0.0.255 192.168.10.0 0.0.0.255
 permit udp any any eq bootps
 permit tcp 192.168.70.0 0.0.0.255 host 192.168.50.10 eq www
 permit udp 192.168.70.0 0.0.0.255 host 192.168.50.10 eq domain
 permit tcp 192.168.70.0 0.0.0.255 host 192.168.50.10 eq domain
 permit ip 192.168.70.0 0.0.0.255 any
 exit
!
interface GigabitEthernet0/0.70
 ip access-group ACL-BRANCH-STUDENTS in
 exit
end
write memory
```

### `R-HQ1` — Engineering HTTP Restriction Policy

```text
enable
configure terminal
ip access-list extended ACL-ENGINEERING
 permit udp any any eq bootps
 deny tcp 192.168.20.0 0.0.0.255 192.168.10.0 0.0.0.255 eq www
 permit ip 192.168.20.0 0.0.0.255 192.168.10.0 0.0.0.255
 permit ip 192.168.20.0 0.0.0.255 any
 exit
!
interface GigabitEthernet0/0.20
 ip access-group ACL-ENGINEERING in
 exit
end
write memory
```

## How to Verify & Test

### 1. Save Configs on All Devices
After applying the ACLs, run `write memory` (or `copy running-config startup-config`) on `R-BR1`, `R-HQ1`, `R-HQ2`, `R-ISP`, and all switches if modified.

### 2. Verify DHCP Still Works Behind the Inbound ACLs
On `HQ-PC3` (Engineering, VLAN 20) and `BR-PC3` (Branch Students, VLAN 70), open Desktop → Command Prompt and run:

```text
ipconfig /release
ipconfig /renew
ipconfig /all
```

Confirm both PCs obtain valid `.21+` IP addresses, gateways, and DNS (`192.168.50.10`).

### 3. Required Connectivity Matrix (16 Tests)

| # | Source | Destination | Expected | Test Method | Result |
| --- | --- | --- | --- | --- | --- |
| 1 | `ADMIN` (`HQ-PC1`) | `ENGINEERING` (`HQ-PC3`) | **PASS** | `ping` | ✅ PASS |
| 2 | `ADMIN` (`HQ-PC1`) | `IT` (`HQ-PC4`) | **PASS** | `ping` | ✅ PASS |
| 3 | `ADMIN` (`HQ-PC1`) | `SERVER` (`192.168.50.10`) | **PASS** | `ping` & Browser `http://www.cmps301.local` | ✅ PASS |
| 4 | `ENGINEERING` (`HQ-PC3`) | `ADMIN` (`HQ-PC1` via DHCP; `ADMIN-WEB` `192.168.10.10`) | **PASS** | `ping` | ✅ PASS |
| 5 | `ENGINEERING` (`HQ-PC3`) | `IT` (`HQ-PC4`) | **PASS** | `ping` | ✅ PASS |
| 6 | `ENGINEERING` (`HQ-PC3`) | `SERVER` (`192.168.50.10`) | **PASS** | `ping` & Browser `http://www.cmps301.local` | ✅ PASS |
| 7 | `IT` (`HQ-PC4`) | `ADMIN` (`HQ-PC1` via DHCP; `ADMIN-WEB` `192.168.10.10`) | **PASS** | `ping` | ✅ PASS |
| 8 | `IT` (`HQ-PC4`) | `ENGINEERING` (`HQ-PC3`) | **PASS** | `ping` | ✅ PASS |
| 9 | `IT` (`HQ-PC4`) | `SERVER` (`192.168.50.10`) | **PASS** | `ping` & Browser `http://www.cmps301.local` | ✅ PASS |
| 10 | `BRANCH-STAFF` (`BR-PC1`) | `ADMIN` (`HQ-PC1` via DHCP; `ADMIN-WEB` `192.168.10.10`) | **PASS** | `ping` & Browser `http://www.admin.local` | ✅ PASS |
| 11 | `BRANCH-STAFF` (`BR-PC1`) | `SERVER` (`192.168.50.10`) | **PASS** | `ping` & Browser `http://www.cmps301.local` | ✅ PASS |
| 12 | `BRANCH-STUDENTS` (`BR-PC3`) | `ADMIN` (`HQ-PC1` via DHCP; `ADMIN-WEB` `192.168.10.10`) | **FAIL** | `ping` & Browser `http://192.168.10.10` | ✅ FAIL (Blocked as expected) |
| 13 | `BRANCH-STUDENTS` (`BR-PC3`) | `SERVER` (`192.168.50.10`) | **PASS** | Browser `http://www.cmps301.local` & `ping` | ✅ PASS |
| 14 | `BRANCH-STUDENTS` (`BR-PC3`) | `DNS` (`192.168.50.10`) | **PASS** | `nslookup www.cmps301.local` | ✅ PASS |
| 15 | `BRANCH-STUDENTS` (`BR-PC3`) | `INTERNET-SERVER` (`198.51.100.10`) | **PASS** | Browser `http://198.51.100.10` & `ping` | ✅ PASS |
| 16 | `ENGINEERING` (`HQ-PC3`) | `ADMIN` using HTTP (`192.168.10.10`) | **FAIL** | Browser `http://www.admin.local` | ✅ FAIL (Blocked as expected) |

### 4. Inspect ACL Hit Counters
After running the tests above, run on `R-BR1` and `R-HQ1`:

```text
show access-lists
```

Verify that both the `permit` and `deny` entries show non-zero match counts.

## Final Deliverables Checklist (`GroupXX.zip`)

1. `GroupXX_EnterpriseNetwork.pkt` — Complete, saved working Packet Tracer file.
2. `GroupXX_CommandEvidence.txt` — Real command outputs captured from the final `.pkt` file (use [`GroupXX_CommandEvidence_template.txt`](GroupXX_CommandEvidence_template.txt)).
3. `GroupXX_Documentation.pdf` — Report covering all 14 required sections from `Group Enterprise Network Project.pdf`.
