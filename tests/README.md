# Project tests

Four layers, each checking the submission from a different angle:

| File | What it checks | Needs |
| --- | --- | --- |
| `test_spec.py` | `security/EnterpriseNetwork_Part4.pkt` against every numbered requirement in the assignment PDF | nothing |
| `test_evidence.py` | `security/dist/Group06.zip`: file names, the 14 PDF sections, and that the command evidence came from the submitted `.pkt` | `pdftotext` |
| `test_batfish.py` | Batfish simulation of the router configs: OSPF, routes, NAT, ACL lines, all 16 connectivity tests, and exhaustive searches for ACL leaks | Batfish in Docker |
| `test_live.py` | The submitted `.pkt` running in real Packet Tracer: DHCP, pings, nslookup, web browsing, NAT, ACL counters, MAC tables. Also writes fresh evidence to `.live/` | Packet Tracer 9.0.1, open and signed in |

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
docker run -d --name batfish -p 127.0.0.1:9996-9997:9996-9997 batfish/allinone
.venv/bin/pytest test_spec.py test_evidence.py test_batfish.py
.venv/bin/pytest -m live test_live.py
```

Set `PKT=/path/to/file.pkt` to run layers 1 and 3 against another file, such as `services/EnterpriseNetwork_Part3.pkt`.

Tests marked `advisory` flag things a TA could question but that the PDF does not strictly require.

## Live Packet Tracer setup (once per machine)

`test_live.py` drives Packet Tracer over its local IPC port (39000) as a registered external app. With Packet Tracer closed, run `packet-tracer-mcp`'s `setup` command so it writes `connection.json` and `packet-tracer-mcp.pta` to `~/.config/cmps301-pt-tests/` and adds the `.pta` to your Packet Tracer `PT.conf`. Its automatic `PT.conf` registration only supports Windows. On Linux, extract `meta` from the AppImage and add the manifest path under `IPC_MANAGER` in `~/pt/PT.conf`.

The live run opens a copy of the zipped `.pkt` in `.live/`. If a different project is open, the live tests skip instead of discarding it.

To regenerate the submitted evidence after changing the network, copy `.live/Group06_CommandEvidence.live.txt` to `security/GroupXX_CommandEvidence_template.txt` and run `python security/build_deliverables.py --group Group06`.
