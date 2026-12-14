#!/usr/bin/env python3
"""Hardware test for eez-psu-ps2k-open against the live EA-PS 2342-06B.

Runs the exact SCPI sequences the extension's shortcuts send, through the same
RPi5 passthrough EEZ Studio uses, and checks every reply layout the shortcut
code parses.

Safety rules observed here:
  - Output state, setpoints and tracking are READ and written back unchanged.
  - Out-of-range writes are used as error-path tests only because scpi.c checks
    the range and returns BEFORE applying anything (APPL line 625, VOLT:PROT
    line 551), so a rejected value cannot disturb the bench.
  - Tracking is never changed: switching it on would step CH2 to CH1.
  - The PDU link is dropped to free port 5025 and restored in a finally block.
"""
import socket, sys, time

PDU = ("192.168.1.59", 5025)
RPI = ("127.0.0.1", 5025)

results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print("  %-46s %s%s" % (name, "PASS" if ok else "FAIL",
                            ("  " + detail) if detail else ""))


class Link:
    def __init__(self, addr, timeout=5):
        self.s = socket.create_connection(addr, timeout=timeout)
        self.s.settimeout(4)

    def ask(self, cmd, wait=0.35):
        self.s.sendall(cmd.encode() + b"\n")
        time.sleep(wait)
        try:
            return self.s.recv(2048).decode(errors="replace").strip()
        except socket.timeout:
            return "<timeout>"

    def send(self, cmd, wait=0.25):
        self.s.sendall(cmd.encode() + b"\n")
        time.sleep(wait)

    def close(self):
        try:
            self.s.close()
        except Exception:
            pass


def pdu(cmd, wait=0.4):
    c = Link(PDU)
    try:
        return c.ask(cmd, wait)
    finally:
        c.close()


def fields(reply, per_ch, label):
    """Split a |-joined two-channel reply and check the field count."""
    parts = reply.split("|")
    if len(parts) != 2:
        return None, "%s: expected 2 channels, got %d (%r)" % (label, len(parts), reply[:60])
    a = [p.split(",") for p in parts]
    for i, ch in enumerate(a):
        if len(ch) != per_ch:
            return None, "%s: CH%d has %d fields, expected %d" % (label, i + 1, len(ch), per_ch)
    return a, ""


def main():
    print("=== freeing port 5025 ===")
    print("  PSU:LINK? before = %s" % pdu("PSU:LINK?"))
    pdu("PSU:LINK OFF")
    time.sleep(2.5)
    if pdu("PSU:LINK?") != "0":
        print("  could not drop the PDU link -- aborting")
        return 1

    try:
        c = Link(RPI)

        # ---------------------------------------------------- identity / Diag
        print("\n=== Diag ===")
        idn = c.ask("*IDN?")
        check("*IDN? is the Open firmware", idn.startswith("EA-Open,PS 2342-06B"), idn)
        check("*IDN? reports 0.5.6", idn.endswith("0.5.6"), idn.split(",")[-1] if "," in idn else idn)

        ver = c.ask("SYST:FW:VER?").split(",")
        check("SYST:FW:VER? has 4 fields", len(ver) == 4, ",".join(ver))
        riser_ok = len(ver) == 4 and all(
            int(v.split(".")[0]) * 100 + int(v.split(".")[1]) >= 504
            for v in ver[1:3] if "." in v)
        check("risers are >= 5.04 (Limits precondition)", riser_ok,
              "riser1=%s riser2=%s" % (ver[1], ver[2]) if len(ver) == 4 else "")

        nom = c.ask("SYST:NOM?").split(",")
        check("SYST:NOM? has 3 fields", len(nom) == 3, ",".join(nom))

        diag_riser = c.ask("DIAG:RISER?")
        check("DIAG:RISER? answers", diag_riser not in ("", "<timeout>"), diag_riser[:50])

        # ------------------------------------------------------- reply layouts
        print("\n=== reply layouts the shortcuts parse ===")
        meas, err = fields(c.ask("MEAS:BOTH?"), 5, "MEAS:BOTH?")
        check("MEAS:BOTH? = 5 fields per channel", meas is not None, err)

        stat, err = fields(c.ask("MEAS:STAT:BOTH?"), 13, "MEAS:STAT:BOTH?")
        check("MEAS:STAT:BOTH? = 13 fields per channel", stat is not None, err)

        setp, err = fields(c.ask("SETP:BOTH?"), 4, "SETP:BOTH?")
        check("SETP:BOTH? = 4 fields per channel", setp is not None, err)

        prot, err = fields(c.ask("PROT:BOTH?"), 2, "PROT:BOTH?")
        check("PROT:BOTH? = 2 fields per channel", prot is not None, err)

        if stat is None or setp is None or prot is None:
            print("\n  reply layout failed -- not attempting writes")
            c.close()
            return 1

        outp_all = c.ask("OUTP:ALL?")
        check("OUTP:ALL? = 2 comma fields", len(outp_all.split(",")) == 2, outp_all)
        trk = c.ask("OUTP:TRAC?")
        check("OUTP:TRAC? is 0 or 1", trk in ("0", "1"), trk)

        # Record what we must not change.
        print("\n=== bench state recorded ===")
        for i in (0, 1):
            print("  CH%d  set %sV/%sA  out=%s   ovp=%sV ocp=%sA"
                  % (i + 1, setp[i][0], setp[i][1], setp[i][2], prot[i][0], prot[i][1]))
        print("  tracking=%s  outputs=%s" % (trk, outp_all))

        # --------------------------------------------- sendChecked() behaviour
        print("\n=== sendChecked() pattern: *CLS;<cmds>;SYST:ERR? ===")
        r = c.ask("*CLS;INST:NSEL 1;SYST:ERR?")
        check("silent chain returns exactly one line", len(r.splitlines()) == 1, repr(r))
        check('clean chain answers 0,"No error"', r.startswith("0,"), r)

        # Error paths. scpi.c validates before applying, so nothing moves.
        r = c.ask("*CLS;INST:NSEL 1;APPL 999;SYST:ERR?")
        check("APPL above nominal -> -222", r.startswith("-222"), r)

        r = c.ask("*CLS;INST:NSEL 3;SYST:ERR?")
        check("INST:NSEL 3 -> -222", r.startswith("-222"), r)

        r = c.ask("*CLS;BOGUS:CMD;SYST:ERR?")
        check("unknown command -> -100", r.startswith("-100"), r)

        # Confirm the rejected APPL really did not move the setpoint.
        setp2, _ = fields(c.ask("SETP:BOTH?"), 4, "SETP:BOTH?")
        check("rejected APPL left CH1 setpoint untouched",
              setp2 is not None and setp2[0][0] == setp[0][0],
              "was %s now %s" % (setp[0][0], setp2[0][0] if setp2 else "?"))

        # Error queue must be empty again after a good chain.
        r = c.ask("*CLS;INST:NSEL 1;SYST:ERR?")
        check("*CLS clears a stale error", r.startswith("0,"), r)

        # ------------------------------------------------- Configure's chain
        print("\n=== Configure chain, writing the SAME values back ===")
        v, i_, out = setp[0][0], setp[0][1], ("ON" if setp[0][2] == "1" else "OFF")
        ovp, ocp = prot[0][0], prot[0][1]
        chain = "INST:NSEL 1;VOLT:PROT %s;CURR:PROT %s;APPL %s,%s;OUTP %s" % (ovp, ocp, v, i_, out)
        print("  %s   (%d B with wrapper)" % (chain, len(chain) + 15))
        r = c.ask("*CLS;" + chain + ";SYST:ERR?", wait=0.6)
        check("Configure chain accepted", r.startswith("0,"), r)

        setp3, _ = fields(c.ask("SETP:BOTH?"), 4, "SETP:BOTH?")
        prot3, _ = fields(c.ask("PROT:BOTH?"), 2, "PROT:BOTH?")
        check("CH1 setpoint unchanged after rewrite",
              setp3 and setp3[0][0] == setp[0][0] and setp3[0][1] == setp[0][1],
              "%s/%s" % (setp3[0][0], setp3[0][1]) if setp3 else "")
        check("CH1 output state unchanged", setp3 and setp3[0][2] == setp[0][2])
        check("CH1 protections unchanged",
              prot3 and prot3[0][0] == prot[0][0] and prot3[0][1] == prot[0][1])

        # ----------------------------------------------------- Clear Alarms
        print("\n=== Clear Alarms ===")
        latched = [f for n, f in zip(("OVP", "OCP", "OPP", "OTP"), stat[0][5:9]) if f == "1"]
        print("  CH1 latched before: %s" % (latched or "none"))
        r = c.ask("*CLS;INST:NSEL 1;OUTP:PROT:CLE;INST:NSEL 2;OUTP:PROT:CLE;SYST:ERR?", wait=0.6)
        check("Clear Alarms chain accepted", r.startswith("0,"), r)

        # ------------------------------------------------------------ Peaks
        print("\n=== Peaks ===")
        for ch in (1, 2):
            c.send("INST:NSEL %d" % ch)
            pk = c.ask("MEAS:PEAK?")
            tc = c.ask("MEAS:TEMP?")
            okp = len(pk.split(",")) == 2
            check("CH%d MEAS:PEAK? = 2 fields" % ch, okp, pk)
            check("CH%d MEAS:TEMP? numeric" % ch,
                  tc.replace("-", "").replace(".", "").isdigit(), tc)
            # Raw calibrated NTC count, lower = hotter. OTP trips < 13056 and
            # clears > 14848 (stage3-bench-verification.md). A healthy bench
            # reads well above the clear threshold, around 22000.
            tn = int(tc) if tc.isdigit() else -1
            check("CH%d NTC count is above the OTP clear threshold" % ch,
                  tn > 14848, "count=%s (trip<13056, clear>14848)" % tc)
            check("CH%d NTC count is NOT a plausible temperature in C" % ch,
                  tn > 200, "proves it must not be printed as degrees")

        # ----------------------------------------------------------- Limits
        print("\n=== Limits (seed from hardware, rewrite same, verify) ===")
        # Exactly the sequence the fixed Limits shortcut uses to seed its dialog.
        seeded = {}
        for ch in (1, 2):
            c.send("INST:NSEL %d" % ch)
            seeded["s%d" % ch] = c.ask("VOLT:SLEW?")
            seeded["p%d" % ch] = c.ask("POW:LIM?")
        check("dialog seeding reads both channels",
              all(v not in ("", "<timeout>") for v in seeded.values()),
              "CH1 %s/%s  CH2 %s/%s" % (seeded["s1"], seeded["p1"], seeded["s2"], seeded["p2"]))
        # The old code defaulted the power limit to nominal. If the hardware
        # really holds 0, that default would have imposed a limit silently.
        check("power limit on the bench is 0 (no soft limit)",
              seeded["p1"] == "0.000" and seeded["p2"] == "0.000",
              "CH1=%s CH2=%s -- nominal default would have been wrong"
              % (seeded["p1"], seeded["p2"]))

        c.send("INST:NSEL 1")
        slew = c.ask("VOLT:SLEW?")
        plim = c.ask("POW:LIM?")
        check("VOLT:SLEW? answers", slew not in ("", "<timeout>"), slew)
        check("POW:LIM? answers", plim not in ("", "<timeout>"), plim)
        if slew not in ("", "<timeout>") and plim not in ("", "<timeout>"):
            r = c.ask("*CLS;INST:NSEL 1;VOLT:SLEW %s;POW:LIM %s;SYST:ERR?" % (slew, plim), wait=0.6)
            check("Limits chain accepted", r.startswith("0,"), r)
            check("VOLT:SLEW unchanged", c.ask("VOLT:SLEW?") == slew)
            check("POW:LIM unchanged", c.ask("POW:LIM?") == plim)

        # ------------------------------------------- held-link guard, measured
        print("\n=== held-link guard ===")
        second = Link(RPI)
        busy = second.ask("*IDN?")
        second.close()
        check("second client gets 'Port already in use'",
              "Port already in use" in busy, repr(busy))

        c.close()

        # ------------------------------------------------------------ summary
        print("\n" + "=" * 62)
        failed = [n for n, ok, _ in results if not ok]
        print("RESULT: %d passed, %d failed" % (len(results) - len(failed), len(failed)))
        for n in failed:
            print("  FAILED: %s" % n)
        print("=" * 62)
        return 1 if failed else 0

    finally:
        pdu("PSU:LINK ON")
        time.sleep(3)
        st, lk = pdu("PSU:STAT?"), pdu("PSU:LINK?")
        print("\nRESTORE  PSU:STAT?=%s  PSU:LINK?=%s  %s"
              % (st, lk, "OK" if lk == "1" and st == "UP" else "*** CHECK THE BENCH ***"))


if __name__ == "__main__":
    sys.exit(main())
