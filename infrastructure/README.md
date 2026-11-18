# Member 1 — Infrastructure handoff

Open `EnterpriseNetwork_Part1.pkt` in Cisco Packet Tracer 9.0 or 9.0.1.
`topology-preview.png` shows the network layout.

## Completed

- Four Cisco 2911 routers, four Cisco 2960 switches, eleven PCs, and three servers.
- All 21 required copper straight-through connections on the assignment's ports.
- HQ VLANs: 10 ADMIN, 20 ENGINEERING, 30 IT, and 50 SERVERS.
- Branch VLANs: 60 BRANCH-STAFF and 70 BRANCH-STUDENTS.
- Required access-port assignments and switch trunks.
- HQ trunks allow VLANs 10,20,30,50; branch trunks allow VLANs 60,70.
- Switch names, port descriptions, and saved switch configurations.
- Router names and enabled physical interfaces, ready for addressing.
- PCs set to DHCP. Server addressing and services remain to be configured.

## Remaining work

**Member 2 — Routing:** Configure router subinterfaces, 802.1Q encapsulation,
VLAN gateways, WAN addresses, OSPF process 1 in area 0, and the Internet default
route with propagation to the internal routers.

**Member 3 — Services:** Configure router DHCP pools and exclusions, static server
addresses, DNS records, HTTP pages, and NAT/PAT on R-HQ2.

**Member 4 — Security and testing:** Configure the required ACL policies, run the
full connectivity matrix, troubleshoot failures, and collect actual command evidence.

PCs will not obtain valid DHCP leases or communicate between VLANs until the
remaining routing and service configurations are complete.

## Switch verification

Run these commands on each switch:

```text
enable
show vlan brief
show interfaces trunk
show interfaces status
show running-config
show startup-config
show mac address-table dynamic
show cdp neighbors
```

Check access-port VLANs against the assignment and confirm that the switch uplinks
are trunking. Allow spanning tree to converge after opening the project.

MAC learning happens when frames arrive. After clients send traffic, check that
source MAC addresses appear on the correct ingress ports and VLANs.

The project passed file checks and opened successfully in Packet Tracer 9.0.1.
Live IOS command evidence and forwarding tests have not been collected. Capture
real outputs from the final project for the group's submission.

Every member should practise configuring and troubleshooting the complete network
before the individual TA assessment.
