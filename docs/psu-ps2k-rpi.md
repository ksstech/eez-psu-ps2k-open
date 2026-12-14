# EA-PS 2342-06B (Open firmware) — RPi5 transport and client arbitration

This document covers the `vh-rp5` host only. It replaces the bridge deployment
guide, because the Open firmware needs no bridge.

All values here were measured on `vh-rp5` on 2026-12-14. Where a claim is not
measured, it says so.

## Architecture

The supply parses SCPI itself. Nothing translates a protocol any more.

```
                      ate-pdu-ext6ch (192.168.1.59)
                                 |  native SCPI over TCP
                                 v
  EEZ Studio  --- TCP 5025 --->  vh-rp5  --- USB CDC --->  EA-PS 2342-06B
  (or any           ser2net      (passthrough,              OpenFW 0.5.6
   SCPI client)                   zero translation)         OpenRiser v5.08
                                 |
                                 +-- vhusbd 7575 (VirtualHere, USB-over-IP)
```

Two transports reach the same command set:

| Transport | Path | Use |
|---|---|---|
| Ethernet, port 5025 | `ser2net` on `vh-rp5` | normal operation |
| Serial, 115200 8N1 | the supply's own USB CDC port, direct or shared by VirtualHere | flashing, calibration, workstation-local use |

The wire protocol is identical on both. The extension needs no route setting.

## Verified state

| Item | Value |
|---|---|
| `ser2net` | 4.6.4, `/usr/sbin/ser2net`, enabled and active |
| Config | `/etc/ser2net.yaml` |
| udev rule | `/etc/udev/rules.d/99-ate-psu-ps2k.rules` |
| Device node | `/dev/ate-psu-ps2k` → `ttyACM3` |
| Supply | `232e:0018`, `PS2342-06B OpenFW` |
| `*IDN?` through 5025 | `EA-Open,PS 2342-06B,2818700657,0.5.6` |
| VirtualHere | `vhusbd` 4.8.9 on port 7575 |

The Python bridge is gone. `ate-psu-ps2k-bridge.service`,
`ate-psu-ps2k-monitor.service` and `.timer` do not exist, and no files remain
under `/opt/ate-psu-ps2k`, `/opt/ea-ps2k` or `/home/vh`.

## Client arbitration — one client at a time

**This is a hard limit of the hardware, not of `ser2net`.** Only one process can
hold the USB CDC device. Raising `max-connections` cannot change that.

While `ate-pdu-ext6ch` has `PSU:LINK ON`, it holds port 5025 continuously, and
`ser2net` holds `/dev/ate-psu-ps2k` for the whole time. EEZ Studio cannot
connect. VirtualHere cannot claim the USB device either.

Free the supply before using EEZ Studio:

```powershell
printf 'PSU:LINK OFF\n' | nc -w 2 192.168.1.59 5025
```

Restore it afterwards:

```powershell
printf 'PSU:LINK ON\n' | nc -w 2 192.168.1.59 5025
```

`PSU:LINK` is a silent SET. It returns nothing. Read `PSU:LINK?` to confirm; it
answers `1` or `0`.

### A second client is NOT refused

Measured behaviour, which differs from what the migration brief expected:

`ser2net` **accepts** the second TCP connection, writes the line
`Port already in use\r\n`, then resets the socket. It does not refuse at the TCP
layer.

A SCPI client therefore connects successfully and reads that sentence where a
reply belongs. `*IDN?` returns `Port already in use`.

The extension guards against this. `qts()` throws when a reply contains that
text, so every shortcut reports a held link instead of parsing the sentence as
instrument data. Without the guard, `Configure` silently fell back to its
42 V / 6 A defaults.

Any other client of port 5025 needs its own equivalent check.

## Idle timeout — measured, then raised to 120 s

`/etc/ser2net.yaml` originally set `timeout: 30`, to release the USB device when
the link went quiet so VirtualHere could attach.

**Measured: the timeout fired after 30.6 s.** `ser2net` closed the connection
with a clean FIN, and a later send failed.

That setting did not work in practice, for two reasons.

1. **It did not help while the PDU was linked.** The PDU polls the supply, so the
   idle timer never expired. The device stayed held for as long as
   `PSU:LINK ON` was set — 3 h 20 min at the time of measurement.
2. **It broke interactive use.** During one short EEZ Studio session the
   instrument disconnected four times, logging "DISCONNECTED after 31 seconds"
   and "after 1 minute, 41 seconds". Connect, read the panel, decide, click —
   and the link was already gone. A `Live` shortcut polling at 100 ms never
   triggers it, but normal use does.

So the 30 s value optimised a rare case at the cost of the common one.

**It is now `timeout: 120`.** Nothing is lost. The USB device is still released
the moment a client disconnects or `PSU:LINK OFF` is sent, which is how the
VirtualHere handover actually works. The idle timer only matters when a client
is connected but silent, and the PDU is never silent.

The repository copy of `ser2net.yaml` carries the same value. The bridge
repository still holds `timeout: 30` in its own copy; that is the stock-firmware
deployment and was deliberately left alone.

## VirtualHere handover

`ser2net` opens `/dev/ate-psu-ps2k` only while a TCP client is connected, so the
USB device is free whenever port 5025 is idle. `cdc_acm` and `vhusbd` cannot
hold the device at the same time.

To flash firmware or calibrate from a workstation:

1. `PSU:LINK OFF` on the PDU, and disconnect EEZ Studio.
2. Attach the device in the VirtualHere client.
3. Work over the COM port.
4. Stop using the device in the VirtualHere client.
5. `PSU:LINK ON` to resume.

Keep **Auto-Use off** in every VirtualHere client, so VirtualHere never takes
the device while the PDU is running. Auto-Use is a per-client setting and cannot
be read from the server.

### Device nickname

Set the nickname from the VirtualHere client: right-click the device, choose
**Rename…**, enter `PSU-EA2342`.

Do not edit `DeviceNicknames` in `/usr/local/etc/virtualhere/config.ini` by hand.
VirtualHere's own documentation gives the format as
`<nickname>,<vendor hex>,<product hex>,<address decimal>` and then says to use
the client instead, "because the address is not accessible until a client is
connected". The server also rewrites `config.ini` while running, so a manual
edit requires stopping the server first — which drops every shared device on the
host.

## Configuration files

`/etc/ser2net.yaml`:

```yaml
%YAML 1.1
---
connection: &ate-psu-ps2k
  accepter: tcp(nodelay=true),5025
  enable: on
  timeout: 120
  connector: serialdev,/dev/ate-psu-ps2k,115200n81,local
  options:
    kickolduser: false
    max-connections: 1
```

`local` asserts DTR on open. The firmware sets its connected flag from the USB
CDC `SET_CONTROL_LINE_STATE` request, so DTR must be asserted or the supply does
not answer.

`kickolduser: false` keeps an established client. A new client is told
`Port already in use` instead of stealing the link.

`/etc/udev/rules.d/99-ate-psu-ps2k.rules`:

```
ACTION=="add", SUBSYSTEM=="usb", ATTRS{idVendor}=="232e", ATTRS{idProduct}=="0018", \
    ATTR{power/control}="on"

SUBSYSTEM=="tty", ATTRS{idVendor}=="232e", ATTRS{idProduct}=="0018", ATTRS{serial}=="PS2342OPEN", \
    SYMLINK+="ate-psu-ps2k"
```

Rule 1 stops Linux USB autosuspend from stalling the supply while idle.

Rule 2 matches `ATTRS{serial}=="PS2342OPEN"`, the SCPI application. The resident
updater at `0xB000` enumerates with the same `232e:0018` but reports
`UPDATER1`, so `/dev/ate-psu-ps2k` never appears while firmware is being
flashed, and `ser2net` cannot race the updater.

## Verification

Identity and build through the passthrough:

```powershell
printf '*IDN?\nSYST:FW:VER?\nSYST:NOM?\n' | nc -w 2 vh-rp5.maree.us 5025
```

Expected, as measured:

```
EA-Open,PS 2342-06B,2818700657,0.5.6
0.5.6,5.08,5.08,<updater>
42.000,6.000,100.000
```

Who holds the link:

```powershell
ss -tnp | grep ':5025'
```

An established peer of `192.168.1.59` is the PDU. Confirm with `PSU:LINK?`.

Which process holds the tty:

```powershell
sudo lsof /dev/ate-psu-ps2k
```

`ser2net` appears only while a TCP client is connected. No output means the USB
device is free for VirtualHere.
