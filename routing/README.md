# Routing Configuration Summary

## Router Addressing

- **R-HQ1:** Router-on-a-stick on `G0/0` with subinterfaces `.10`, `.20`, `.30`, and `.50` (802.1Q IDs match). WAN `G0/1` is `10.0.0.5/30`.
- **R-BR1:** Subinterfaces `G0/0.60` and `G0/0.70`. WAN `G0/1` is `10.0.0.2/30`.
- **R-HQ2:** `G0/0` is `10.0.0.6/30`, `G0/1` is `10.0.0.1/30`, and `G0/2` is `203.0.113.2/30`.
- **R-ISP:** `G0/0` is `203.0.113.1/30`, and `G0/1` is `198.51.100.1/24`.

## Routing Configuration

- **OSPF:** Process `1`, area `0`, on R-HQ1, R-HQ2, and R-BR1 only. R-ISP does not participate.
- **Passive interfaces:** All LAN subinterfaces are passive, so no OSPF hellos are sent toward PCs.
- **Default route:** Static route `0.0.0.0/0` through `203.0.113.1` on R-HQ2, propagated to R-HQ1 and R-BR1 using `default-information originate`.
- **Router IDs:**
  - R-HQ1: `1.1.1.1`
  - R-HQ2: `2.2.2.2`
  - R-BR1: `3.3.3.3`

## How to Test

### 1. Interface Status

Run the following command on every router:

```text
show ip interface brief
```

All used interfaces and subinterfaces should be `up/up`. If a subinterface is down:

- Check the switch trunk with `show interfaces trunk` on SW-HQ1 and SW-BR1.
- Verify that `G0/0` is enabled with `no shutdown`.

### 2. OSPF Neighbors

Run:

```text
show ip ospf neighbor
```

- R-HQ2 should show two neighbors: `1.1.1.1` and `3.3.3.3`.
- R-HQ1 and R-BR1 should each show one neighbor: `2.2.2.2`.
- Each neighbor state should be `FULL` (`FULL/DR` or `FULL/BDR` is also valid).

### 3. Routing Tables

Run:

```text
show ip route
```

| Router | Expected routes                                                                                                                                   |
| ------ | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| R-HQ1  | OSPF routes for `192.168.60.0/24`, `192.168.70.0/24`, and `10.0.0.0/30`, plus `O*E2 0.0.0.0/0 via 10.0.0.6`                                       |
| R-BR1  | OSPF routes for `192.168.10.0/24`, `192.168.20.0/24`, `192.168.30.0/24`, `192.168.50.0/24`, and `10.0.0.4/30`, plus `O*E2 0.0.0.0/0 via 10.0.0.1` |
| R-HQ2  | All six `192.168.x.0/24` LANs as OSPF routes, plus `S* 0.0.0.0/0 via 203.0.113.1`                                                                 |
| R-ISP  | Connected routes only; no OSPF routes                                                                                                             |

### 4. Protocol Configuration

Run the following command on the three internal routers:

```text
show ip protocols
```

The output should show OSPF process `1` with the correct networks and passive subinterfaces.

### 5. End-to-End Router Pings

All configured pings below should succeed:

```text
R-BR1# ping 192.168.10.1v
R-BR1# ping 192.168.50.1
R-BR1# ping 192.168.20.1
R-HQ1# ping 192.168.60.1
R-HQ1# ping 192.168.70.1
R-HQ2# ping 203.0.113.1
R-HQ2# ping 198.51.100.10
```

The ping to `198.51.100.10` is still not configured.
