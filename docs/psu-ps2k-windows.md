# EA-PS 2342-06B (Open firmware) — workstation connection

This replaces the bridge guide. The Open firmware needs no Python, no
`pyserial` and no bridge process on the workstation.

Applies to Windows, macOS and Linux. Only the port name differs.

## Install the extension

1. Download `eez-psu-ps2k-open-<version>.zip` from the repository's Releases
   page. Take the release asset, not the "Source code" archive.
2. In EEZ Studio: **Extensions Manager** → the menu icon, top right →
   **Install Extension**.
3. Safari auto-unzips downloads. If you get a folder rather than a `.zip`,
   turn off "Open safe files after downloading" in Safari, or re-zip the
   folder's contents flat.

Then **Instruments** → **Add Instrument** → **EA-Open PS2000B Series**.

## Choose a transport

Both carry the same commands. Pick one when adding the instrument.

### Ethernet — the usual choice

| Field | Value |
|---|---|
| Address | `vh-rp5.maree.us` |
| Port | `5025` |

`ser2net` on the RPi5 moves bytes between the port and the supply's USB CDC
interface. It translates nothing.

**Only one client may hold the supply.** If `ate-pdu-ext6ch` has
`PSU:LINK ON`, EEZ Studio cannot connect, and every shortcut reports that the
supply is held. Free it first:

```powershell
printf 'PSU:LINK OFF\n' | nc -w 2 192.168.1.59 5025
```

See [psu-ps2k-rpi.md](psu-ps2k-rpi.md) for the arbitration rules and the
measured 30-second idle timeout.

### Serial — direct USB, or VirtualHere

| Field | Value |
|---|---|
| Baud | 115200 |
| Data bits | 8 |
| Stop bits | 1 |
| Parity | none |
| Flow control | none |

The port name depends on how the supply is attached:

| Host | Direct USB | Via VirtualHere |
|---|---|---|
| Windows | `COMn` | `COMn` |
| macOS | `/dev/cu.usbmodem*` | `/dev/cu.usbmodem*` |
| Linux | `/dev/ttyACMn` | `/dev/ttyACMn` |

For VirtualHere, attach `PS2342-06B OpenFW` in the client first. The supply must
not be held by `ser2net` at the time, so set `PSU:LINK OFF` and disconnect EEZ
Studio's Ethernet session before attaching.

On a Linux workstation, install `99-ate-psu-ps2k.rules` from the repository root
so USB autosuspend does not stall the supply while idle.

## Confirm the link

Use the EEZ Studio terminal:

```
*IDN?
```

Expected:

```
EA-Open,PS 2342-06B,2818700657,0.5.6
```

A reply of `Port already in use` means another client holds the supply. The
shortcuts detect this and say so; the raw terminal does not.

## Shortcuts

| Shortcut | Does |
|---|---|
| Configure | sets V, I, output, OVP and OCP for both channels |
| Live | continuous readout, with OVP/OCP/OPP/OTP and riser-link flags |
| Output | reads the real output state, then changes either channel |
| CH1/CH2 On/Off, Both On/Off | output switching |
| Clear Alarms | clears latched protections on both channels |
| Tracking | CH2 follows CH1, settable remotely on this firmware |
| Limits | slew rate and power limit; needs riser firmware 5.04 or later |
| Peaks | lowest voltage, highest current, channel temperature |
| Diag | identity, firmware of front, risers and updater, nominals, per-channel state |
| Reset | `*RST` |

There is no Logger shortcut. `LOG:START` and `LOG:STOP` were bridge features and
never existed in the supply. Use the charting built into EEZ Studio.

### Stopping a running shortcut

`Live` runs until you stop it. The Stop button sits in the toolbar of the
**Scripts** section only. If you started the shortcut from another section, open
**Scripts** in the left navigation to reach it. Toasts open at the bottom right,
so they do not cover the button.

### Output refused

`OUTP` answers `-221` while a protection is still latched. The shortcuts report
this and name **Clear Alarms**. Clear the latch, then switch the output on. If a
protection latches again immediately, its cause is still present.

## Multi-line toasts

EEZ Studio does not set `white-space: pre-line` on the toast body, so `\n`
collapses to a space. Every shortcut here injects the rule once per session.
See [eez-live-toast-pattern.md](eez-live-toast-pattern.md).
