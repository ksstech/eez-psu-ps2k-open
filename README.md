# eez-ea-ps2k-open

EEZ Studio instrument extension for the **EA Elektro-Automatik PS 2000B Triple
series** dual-output power supply running native SCPI-99 open firmware.

The supply parses SCPI itself. EEZ Studio talks to it directly, over Ethernet
or over its USB CDC serial port. No translator and no helper process is
involved on either side.

## Requirements

| Item | Value |
|---|---|
| Supply | EA-PS 2342-06B or another PS 2000B Triple model |
| Front firmware | `0.5.6` or later |
| Riser firmware | `5.04` or later (`5.08` tested) |
| EEZ Studio | `0.29.0` or later |

Confirm the firmware with `*IDN?`:

```
EA-Open,PS 2342-06B,2818700657,0.5.6
```

`SYST:FW:VER?` reports front, both risers and the updater:

```
0.5.6,5.08,5.08,0.2.0
```

Slew rate and power limit need riser `5.04` or later. The Limits shortcut
checks this and reports the riser build if it is too old.

## Install

1. Download `eez-ea-ps2k-open-<version>.zip` from the Releases page. Take the
   release asset, not the "Source code" archive.
2. In EEZ Studio open **Extensions Manager**, then the menu icon at the top
   right, then **Install Extension**.
3. Open **Instruments**, then **Add Instrument**, then **EA-Open PS2000B
   Series**.

Safari unzips downloads automatically. If you get a folder instead of a `.zip`,
turn off "Open safe files after downloading", or zip the folder's contents flat.

## Transports

Both carry the same command set. Choose one when you add the instrument.

| Transport | Settings |
|---|---|
| Ethernet | host `vh-rp5.maree.us`, port `5025` |
| Serial | `115200 8N1`, no parity, no flow control |

Ethernet reaches the supply through a raw TCP to USB-CDC passthrough on the
RPi5. It moves bytes and translates nothing.

Serial is the supply's own USB CDC port, either plugged into the workstation or
shared over the LAN by VirtualHere.

**Only one client may hold the supply at a time.** This is a limit of the USB
CDC device, not of the passthrough. See
[docs/psu-ps2k-rpi.md](docs/psu-ps2k-rpi.md) for the arbitration rules.

## Shortcuts

| Shortcut | Does |
|---|---|
| Configure | sets V, I, output, OVP and OCP for both channels |
| Live | continuous readout with OVP/OCP/OPP/OTP and riser-link flags |
| Output | reads the real output state, then changes either channel |
| CH1/CH2 On/Off | switches one channel |
| Both On/Off | switches both with a single `OUTP:ALL` |
| Clear Alarms | clears latched protections on both channels |
| Tracking | CH2 follows CH1; settable remotely on this firmware |
| Limits | slew rate and power limit |
| Peaks | lowest voltage, highest current, channel NTC count |
| Diag | identity, firmware, nominals and per-channel state |
| Reset | `*RST` |

There is no logging shortcut. Use the charting built into EEZ Studio.

Every dialog reads the hardware before it opens, so it never asserts a state it
has not measured.

## Command reference

Usable in the EEZ Studio terminal. Each was read from the firmware's own parser.

| Command | Answers |
|---|---|
| `*IDN?` | `EA-Open,PS 2342-06B,<serial>,0.5.6` |
| `SYST:FW:VER?` | front, riser1, riser2, updater |
| `SYST:NOM?` | `42.000,6.000,100.000` — V, A, W |
| `SYST:ERR?` | `0,"No error"`, or the first fault |
| `INST:NSEL 1\|2` | selects the channel for the commands below |
| `APPL <v>[,<i>]` | sets level on the selected channel |
| `OUTP ON\|OFF` | output on the selected channel |
| `OUTP:ALL ON\|OFF` | both outputs in one command |
| `OUTP:ALL?` | `1,0` style |
| `OUTP:TRAC ON\|OFF`, `OUTP:TRAC?` | tracking |
| `OUTP:PROT:CLE` | clears latched protections |
| `VOLT:PROT <v>`, `CURR:PROT <i>` | OVP and OCP, maximum nominal x 1.1 |
| `VOLT:SLEW <v>`, `POW:LIM <w>` | riser `5.04` or later |
| `MEAS:BOTH?` | 5 fields per channel: `v,i,on,CV\|CC,trk` |
| `MEAS:STAT:BOTH?` | 13 fields: the above plus `ovp,ocp,opp,ot,remote,comm_ok,rst_flt,comm_flt` |
| `SETP:BOTH?` | 4 fields per channel: `vset,iset,on,trk` |
| `PROT:BOTH?` | 2 fields per channel: `ovp,ocp` |
| `MEAS:PEAK?` | `vmin,ipeak` for the selected channel |
| `MEAS:TEMP?` | raw calibrated NTC count, **not degrees** |

Two rules govern every write:

**SET commands are silent.** They answer only through the error queue. Append
`;SYST:ERR?` to confirm one took effect. The shortcuts send
`*CLS;<chain>;SYST:ERR?` as a single line, so the reply describes that chain
alone.

**A chained line must stay under 199 bytes.** The longest chain any shortcut
builds measures 85 bytes.

`OUTP` answers `-221` when it refuses ON because a protection is still latched.
Run Clear Alarms first.

`MEAS:TEMP?` returns a raw calibrated NTC count where **lower is hotter**. OTP
trips below `13056` and clears above `14848`. A healthy bench reads near
`22000`. No count-to-degree conversion is published, so the count is shown
as-is.

## Repository structure

```
eezstudio/            the extension itself; this folder becomes the zip
  package.json        version, properties and all shortcut scripts
  psu_ps2k.idf        instrument definition; its name and guid win over package.json
  psu_ps2k.sdl        SCPI definition stub
  image.png           instrument picture
docs/                 deployment and reference notes
test/hw_test.py       hardware test against a live supply
ser2net.yaml          RPi5 passthrough config, copy to /etc/ser2net.yaml
99-ate-psu-ps2k.rules udev rule, copy to /etc/udev/rules.d/
build-extension-zip.py  builds the release zip
```

## Build and release

```powershell
python3 build-extension-zip.py
```

It reads the version from `package.json` and always writes a flat zip. A nested
`package.json` is what makes EEZ Studio fail with "Failed to read description",
so the layout cannot produce that error.

```powershell
git tag vX.Y.Z && git push origin vX.Y.Z
```

```powershell
gh release create vX.Y.Z eez-ea-ps2k-open-X.Y.Z.zip --title "vX.Y.Z" --notes "..."
```

Compile-check the shortcuts before every release. A shortcut script is a JSON
string, so a JavaScript syntax error passes JSON parsing, `git diff` and the zip
build untouched, and only appears when a user clicks the button:

```powershell
node ../tools/check-shortcuts.js eezstudio/package.json
```

## Testing

`test/hw_test.py` runs the exact SCPI sequences the shortcuts send, against a
live supply, and checks every reply layout the shortcut code parses. Run it on
a host that can reach the supply:

```powershell
python3 -I test/hw_test.py
```

It frees the port, runs 40 checks, and restores the previous state in a finally
block. Setpoints, output state and protections are read and written back
unchanged. Tracking is never altered, because enabling it would step CH2 to
CH1.

## License

MIT — see [LICENSE](LICENSE).
