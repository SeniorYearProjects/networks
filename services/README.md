# Network Services Configuration Summary

Project file: `EnterpriseNetwork_Part3.pkt` (built on `../routing/EnterpriseNetwork_Part2.pkt`).

## Summary of Changes

- **DHCP:** Five pools on the internal routers: R-HQ1 serves VLANs 10, 20, and 30, and R-BR1 serves VLANs 60 and 70. Addresses `.1 – .20` are excluded in every pool.
- **DNS:** DNS-WEB runs the DNS service with three A records.
- **Servers:** DNS-WEB, ADMIN-WEB, and INTERNET-SERVER use static addresses. HTTP pages are configured on all three servers.
- **NAT/PAT:** R-HQ2 translates the six internal LANs to `203.0.113.2` (`G0/2`) using overload.

### DHCP Pools

| Pool              | Router | VLAN | Network           | Excluded                        | Default gateway | DNS server      |
| ----------------- | ------ | ---- | ----------------- | ------------------------------- | --------------- | --------------- |
| `HQ-ADMIN`        | R-HQ1  | 10   | `192.168.10.0/24` | `192.168.10.1 – 192.168.10.20`  | `192.168.10.1`  | `192.168.50.10` |
| `HQ-ENGINEERING`  | R-HQ1  | 20   | `192.168.20.0/24` | `192.168.20.1 – 192.168.20.20`  | `192.168.20.1`  | `192.168.50.10` |
| `HQ-IT`           | R-HQ1  | 30   | `192.168.30.0/24` | `192.168.30.1 – 192.168.30.20`  | `192.168.30.1`  | `192.168.50.10` |
| `BRANCH-STAFF`    | R-BR1  | 60   | `192.168.60.0/24` | `192.168.60.1 – 192.168.60.20`  | `192.168.60.1`  | `192.168.50.10` |
| `BRANCH-STUDENTS` | R-BR1  | 70   | `192.168.70.0/24` | `192.168.70.1 – 192.168.70.20`  | `192.168.70.1`  | `192.168.50.10` |

### DNS Records (DNS-WEB)

| Name                | Type | Address         |
| ------------------- | ---- | --------------- |
| `www.cmps301.local` | A    | `192.168.50.10` |
| `dns.cmps301.local` | A    | `192.168.50.10` |
| `www.admin.local`   | A    | `192.168.10.10` |

### Servers

| Server          | VLAN | IP address      | Mask            | Gateway        | DNS server      | Services  | Page text                                                      |
| --------------- | ---- | --------------- | --------------- | -------------- | --------------- | --------- | -------------------------------------------------------------- |
| DNS-WEB         | 50   | `192.168.50.10` | `255.255.255.0` | `192.168.50.1` | `192.168.50.10` | DNS, HTTP | CMPS301 Engineering Corporation / Internal Network Web Portal |
| ADMIN-WEB       | 10   | `192.168.10.10` | `255.255.255.0` | `192.168.10.1` | `192.168.50.10` | HTTP      | CMPS301 Administration Web Server                              |
| INTERNET-SERVER | —    | `198.51.100.10` | `255.255.255.0` | `198.51.100.1` | —               | HTTP      | CMPS301 External Internet Server                               |

The DHCP service is off on all three servers.

### NAT/PAT (R-HQ2)

| Item                | Value                                     |
| ------------------- | ----------------------------------------- |
| Inside interfaces   | `G0/0`, `G0/1`                            |
| Outside interface   | `G0/2`                                    |
| Translated networks | Standard ACL `1`: `192.168.10, 20, 30, 50, 60, 70.0/24` |
| Inside global       | `203.0.113.2` (overload)                  |

## Configuration Commands

### R-HQ1 — DHCP

```text
enable
configure terminal
ip dhcp excluded-address 192.168.10.1 192.168.10.20
ip dhcp excluded-address 192.168.20.1 192.168.20.20
ip dhcp excluded-address 192.168.30.1 192.168.30.20
!
ip dhcp pool HQ-ADMIN
 network 192.168.10.0 255.255.255.0
 default-router 192.168.10.1
 dns-server 192.168.50.10
 exit
ip dhcp pool HQ-ENGINEERING
 network 192.168.20.0 255.255.255.0
 default-router 192.168.20.1
 dns-server 192.168.50.10
 exit
ip dhcp pool HQ-IT
 network 192.168.30.0 255.255.255.0
 default-router 192.168.30.1
 dns-server 192.168.50.10
 exit
end
write memory
```

### R-BR1 — DHCP

```text
enable
configure terminal
ip dhcp excluded-address 192.168.60.1 192.168.60.20
ip dhcp excluded-address 192.168.70.1 192.168.70.20
!
ip dhcp pool BRANCH-STAFF
 network 192.168.60.0 255.255.255.0
 default-router 192.168.60.1
 dns-server 192.168.50.10
 exit
ip dhcp pool BRANCH-STUDENTS
 network 192.168.70.0 255.255.255.0
 default-router 192.168.70.1
 dns-server 192.168.50.10
 exit
end
write memory
```

### R-HQ2 — PAT

```text
enable
configure terminal
access-list 1 permit 192.168.10.0 0.0.0.255
access-list 1 permit 192.168.20.0 0.0.0.255
access-list 1 permit 192.168.30.0 0.0.0.255
access-list 1 permit 192.168.50.0 0.0.0.255
access-list 1 permit 192.168.60.0 0.0.0.255
access-list 1 permit 192.168.70.0 0.0.0.255
!
interface GigabitEthernet0/0
 ip nat inside
 exit
interface GigabitEthernet0/1
 ip nat inside
 exit
interface GigabitEthernet0/2
 ip nat outside
 exit
!
ip nat inside source list 1 interface GigabitEthernet0/2 overload
end
write memory
```

### Servers (Packet Tracer GUI)

1. **IP addressing:** Desktop → IP Configuration → Static, using the values in the Servers table.
2. **DNS (DNS-WEB):** Services → DNS → set the service On, then add the three A records.
3. **HTTP (all three servers):** Services → HTTP → set HTTP On, edit `index.html`, and save:

DNS-WEB:

```html
<html>
<body>
<h1>CMPS301 Engineering Corporation</h1>
<p>Internal Network Web Portal</p>
</body>
</html>
```

INTERNET-SERVER:

```html
<html>
<body>
<h1>CMPS301 External Internet Server</h1>
</body>
</html>
```

ADMIN-WEB:

```html
<html>
<body>
<h1>CMPS301 Administration Web Server</h1>
</body>
</html>
```

### PCs

All 11 PCs use DHCP. To renew a lease, open Desktop → Command Prompt:

```text
ipconfig /release
ipconfig /renew
```

## How to Test

### 1. DHCP Pools and Leases

On R-HQ1 and R-BR1, run:

```text
show ip dhcp pool
show ip dhcp binding
```

- R-HQ1 shows the HQ-ADMIN, HQ-ENGINEERING, and HQ-IT pools and 7 bindings (HQ-PC1 – HQ-PC7).
- R-BR1 shows the BRANCH-STAFF and BRANCH-STUDENTS pools and 4 bindings (BR-PC1 – BR-PC4).
- Every leased address is `.21` or higher.

### 2. PC Addressing

On each PC, run:

```text
ipconfig /all
```

| PC                     | VLAN | Address range       | Gateway        | DNS server      |
| ---------------------- | ---- | ------------------- | -------------- | --------------- |
| HQ-PC1, HQ-PC2         | 10   | `192.168.10.21–254` | `192.168.10.1` | `192.168.50.10` |
| HQ-PC3, HQ-PC5         | 20   | `192.168.20.21–254` | `192.168.20.1` | `192.168.50.10` |
| HQ-PC4, HQ-PC6, HQ-PC7 | 30   | `192.168.30.21–254` | `192.168.30.1` | `192.168.50.10` |
| BR-PC1, BR-PC2         | 60   | `192.168.60.21–254` | `192.168.60.1` | `192.168.50.10` |
| BR-PC3, BR-PC4         | 70   | `192.168.70.21–254` | `192.168.70.1` | `192.168.50.10` |

### 3. DNS

From the Command Prompt of any PC, run:

```text
nslookup www.cmps301.local
nslookup dns.cmps301.local
nslookup www.admin.local
```

| Name                | Expected        |
| ------------------- | --------------- |
| `www.cmps301.local` | `192.168.50.10` |
| `dns.cmps301.local` | `192.168.50.10` |
| `www.admin.local`   | `192.168.10.10` |

### 4. HTTP

Open these URLs from any PC (Desktop → Web Browser):

| URL                        | Expected page                                                 |
| -------------------------- | ------------------------------------------------------------- |
| `http://www.cmps301.local` | CMPS301 Engineering Corporation / Internal Network Web Portal |
| `http://www.admin.local`   | CMPS301 Administration Web Server                             |
| `http://198.51.100.10`     | CMPS301 External Internet Server                              |

### 5. NAT/PAT

From a PC, open `http://198.51.100.10` or run `ping 198.51.100.10`. Then, on R-HQ2, run:

```text
show ip nat translations
show ip nat statistics
```

- Translations show inside global `203.0.113.2:<port>`, the PC's `192.168.x.x` as inside local, and `198.51.100.10` as outside.
- Statistics list `G0/2` as outside and `G0/0` and `G0/1` as inside.

## Notes for ACLs

- ACL `1` on R-HQ2 is used by NAT.
- BRANCH-STUDENTS receives DHCP from R-BR1 `G0/0.70`. An inbound ACL on that subinterface must permit DHCP (`udp eq bootps`).
