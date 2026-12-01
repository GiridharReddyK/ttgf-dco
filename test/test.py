# SPDX-License-Identifier: Apache-2.0
# RTL tests T1..T8 for tt_um_ttgf_dco. clk = 10 MHz, W = 256 unless stated.
import os
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, FallingEdge, Timer
from cocotb.handle import Force, Release
from cocotb.utils import get_sim_time

RESULTS = []

# Gate-level mode: the CI runs `make GATES=yes` (zero-delay PDK models, flattened netlist).
GL = os.environ.get("GATES", "") == "yes"
GL_REASON = "needs delays, ring oscillator at zero delay"


def rec(name, ok, info=""):
    RESULTS.append((name, ok, info, get_sim_time(unit="us")))
    cocotb.log.info(f"{name}: {'PASS' if ok else 'FAIL'} {info}")


def uio(mode=0, run=0, wsel=0):
    return (mode & 1) | ((run & 1) << 1) | ((wsel & 3) << 2)


async def start(dut, ui=0, mode=0, run=0, wsel=0, clk=True):
    if clk:
        cocotb.start_soon(Clock(dut.clk, 100, unit="ns").start())
    dut.ena.value = 1
    dut.ui_in.value = ui
    dut.uio_in.value = uio(mode, run, wsel)
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 3)


def S(dut):
    return int(dut.uo_out.value) & 0x3F


def locked(dut):
    return (int(dut.uio_out.value) >> 4) & 1


def done(dut):
    return (int(dut.uio_out.value) >> 5) & 1


def passed(dut):
    return (int(dut.uio_out.value) >> 6) & 1


async def wait_lock(dut, maxcyc=40000):
    for _ in range(maxcyc // 50):
        await ClockCycles(dut.clk, 50)
        if locked(dut):
            return True
    return False


def ctrl(dut):
    return dut.user_project.u_ctrl


async def pause_monitor(dut, log):
    """T3: every S change has dco_en low for >= 4 clk cycles before and after."""
    c = ctrl(dut)
    low = 0          # consecutive clk cycles dco_en was low up to now
    last_s = None
    since_change = None
    last_en_low_before = None
    while True:
        await RisingEdge(dut.clk)
        en = int(c.dco_en.value)
        s = (int(c.sel_tap.value), int(c.sel_fine.value))
        if last_s is not None and s != last_s:
            if en or low < 4:
                log.append(f"S change with dco_en={en} low_before={low}")
            since_change = 0
            before_ok = low
        last_s = s
        if since_change is not None:
            if en and since_change < 4:
                log.append(f"dco_en high {since_change} cycles after S change")
                since_change = None
            else:
                since_change += 1
                if since_change > 4:
                    since_change = None
        low = 0 if en else low + 1


async def run_fll(dut, ui, wsel=0, settle=True):
    dut.ui_in.value = ui
    dut.uio_in.value = uio(0, 1, wsel)
    return await wait_lock(dut)


@cocotb.test(skip=GL)
async def test_all(dut):
    # ---- T1 reset
    await start(dut, ui=36)
    ok = int(dut.uio_oe.value) == 0xF0 and int(ctrl(dut).dco_en.value) == 0
    ok = ok and "x" not in str(dut.uo_out.value).lower() and "z" not in str(dut.uio_out.value).lower()
    ok = ok and int(dut.uio_out.value) & 0x7F == 0
    rec("T1 reset", ok, f"uio_oe={int(dut.uio_oe.value):#x} uo={dut.uo_out.value} uio_out={dut.uio_out.value}")

    # ---- T2 + T3 FLL locks at three targets, with the pause monitor running
    viol = []
    mon = cocotb.start_soon(pause_monitor(dut, viol))
    t2_ok = True
    t2_info = []
    for ui in ((36,) if os.environ.get('QUICK') else (34, 36, 38)):
        dut.uio_in.value = uio(0, 0, 0)
        await ClockCycles(dut.clk, 20)
        lk = await run_fll(dut, ui)
        await ClockCycles(dut.clk, 700)
        cnt = int(ctrl(dut).cnt.value) if False else int(dut.user_project.cnt.value)
        T = 4 * ui
        # re-read the last completed count: wait until counter stopped
        for _ in range(400):
            await RisingEdge(dut.clk)
            if int(dut.user_project.cnt_active.value) == 0 and int(ctrl(dut).st.value) in (8, 9):
                break
        cnt = int(dut.user_project.cnt.value)
        err = abs(cnt - T) / T * 100
        good = lk and locked(dut) == 1 and err <= 4.0
        t2_ok &= good
        t2_info.append(f"ui={ui} S={S(dut)} cnt={cnt} T={T} err={err:.1f}%")
    rec("T2 FLL lock x3", t2_ok, "; ".join(t2_info))
    mon.cancel()
    if os.environ.get('QUICK'):
        print(RESULTS, viol[:3], S(dut))
        return
    rec("T3 pause rule", len(viol) == 0, f"violations={len(viol)} {viol[:2]}")
    sS_ui36 = None

    # ---- T5 run=0 stops pre16, ena=0 stops pre16
    async def toggles(n):
        c = 0
        prev = (int(dut.uio_out.value) >> 7) & 1
        for _ in range(n):
            await ClockCycles(dut.clk, 1)
            v = (int(dut.uio_out.value) >> 7) & 1
            c += v != prev
            prev = v
        return c
    dut.uio_in.value = uio(0, 1, 0)
    dut.ui_in.value = 36
    await ClockCycles(dut.clk, 50)
    run_t = await toggles(300)
    dut.uio_in.value = uio(0, 0, 0)
    await ClockCycles(dut.clk, 3)
    stop_t = await toggles(100)
    dut.uio_in.value = uio(0, 1, 0)
    await ClockCycles(dut.clk, 60)
    dut.ena.value = 0
    await ClockCycles(dut.clk, 3)
    stop2 = await toggles(100)
    dut.ena.value = 1
    rec("T5 stop on run=0 / ena=0", run_t > 0 and stop_t == 0 and stop2 == 0,
        f"toggles running={run_t} run0={stop_t} ena0={stop2}")

    # ---- T6 window select 1 (W=1024): count ~ 4x
    async def one_count(wsel, ui, ncyc):
        # first completed measurement after a run edge (S = 24 for both windows)
        dut.uio_in.value = uio(0, 0, wsel)
        await ClockCycles(dut.clk, 20)
        dut.ui_in.value = ui
        dut.uio_in.value = uio(0, 1, wsel)
        for _ in range(ncyc):
            await RisingEdge(dut.clk)
            if int(ctrl(dut).st.value) == 9:
                return int(dut.user_project.cnt.value), S(dut)
        return None, S(dut)
    c256, s256 = await one_count(0, 36, 1000)
    c1k, s1k = await one_count(1, 36, 3000)
    ratio = (c1k / c256) if c256 and c1k else 0
    okr = bool(c256 and c1k and s256 == s1k and abs(ratio / 4 - 1) <= 0.05)
    rec("T6 window select 1", okr, f"c256={c256} (S={s256}) c1024={c1k} (S={s1k}) ratio={ratio:.3f}")

    # ---- T7 boundary
    sbad = False
    for ui, exp in ((0, 0), (255, 47)):
        await start(dut, ui=ui, clk=False)
        dut.uio_in.value = uio(0, 1, 0)
        reached = 0
        for _ in range(150):
            await ClockCycles(dut.clk, 100)
            if S(dut) > 47:
                sbad = True
            if S(dut) == exp:
                reached += 1
                if reached > 12:
                    break
        rec(f"T7 boundary ui={ui}", S(dut) == exp and locked(dut) == 0 and not sbad,
            f"S={S(dut)} locked={locked(dut)}")
    dut.uio_in.value = uio(0, 0, 0)

    # ---- T4 BIST
    await start(dut, ui=0, clk=False)
    dut.uio_in.value = uio(1, 1, 0)
    for _ in range(400):
        await ClockCycles(dut.clk, 100)
        if done(dut):
            break
    rd = {}
    for k in range(8):
        dut.ui_in.value = k
        await ClockCycles(dut.clk, 6)
        rd[k] = int(dut.uo_out.value)
    mn = rd[1] | (rd[2] << 8)
    mx = rd[3] | (rd[4] << 8)
    rec("T4 BIST", done(dut) == 1 and passed(dut) == 1 and mn > 0 and mx >= 2.5 * mn and rd[5] == 0
        and rd[0] == 0xE0 and rd[6] == 0 and rd[7] == 0,
        f"done={done(dut)} pass={passed(dut)} min={mn} max={mx} ratio={mx/max(mn,1):.2f} viol={rd[5]} b0={rd[0]:#x}")

    # ---- T8 invalid input
    # BIST persistence after run goes low
    dut.uio_in.value = uio(1, 0, 0)
    await ClockCycles(dut.clk, 20)
    dut.ui_in.value = 0
    await ClockCycles(dut.clk, 6)
    p_ok = done(dut) == 1 and passed(dut) == 1 and int(dut.uo_out.value) == 0xE0
    rec("T8a BIST results persist", p_ok, f"uo={int(dut.uo_out.value):#x}")
    # mid-BIST abort
    dut.uio_in.value = uio(1, 1, 0)
    await ClockCycles(dut.clk, 1500)
    dut.uio_in.value = uio(1, 0, 0)
    await ClockCycles(dut.clk, 30)
    dut.ui_in.value = 0
    await ClockCycles(dut.clk, 6)
    rec("T8b abort mid-BIST", done(dut) == 0 and passed(dut) == 0 and int(ctrl(dut).dco_en.value) == 0,
        f"done={done(dut)} pass={passed(dut)}")
    # mode/window change while running ignored (FLL, W=256)
    await start(dut, ui=36, clk=False)
    dut.uio_in.value = uio(0, 1, 0)
    await ClockCycles(dut.clk, 400)
    dut.uio_in.value = uio(1, 1, 3)
    await ClockCycles(dut.clk, 600)
    ign = int(ctrl(dut).mode_l.value) == 0 and int(ctrl(dut).wsel_l.value) == 0 and (int(dut.uo_out.value) & 0xC0) == 0
    rec("T8c mode/window latched", ign, f"mode_l={int(ctrl(dut).mode_l.value)} wsel_l={int(ctrl(dut).wsel_l.value)}")
    # mid-FLL abort
    dut.uio_in.value = uio(0, 1, 0)
    await ClockCycles(dut.clk, 5)
    dut.uio_in.value = uio(0, 0, 0)
    await ClockCycles(dut.clk, 20)
    s_hold = S(dut)
    await ClockCycles(dut.clk, 50)
    rec("T8d abort mid-FLL", locked(dut) == 0 and int(ctrl(dut).dco_en.value) == 0 and S(dut) == s_hold,
        f"locked={locked(dut)} S={S(dut)}")
    # reset mid-run
    dut.uio_in.value = uio(0, 1, 0)
    await ClockCycles(dut.clk, 800)
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)
    ok = int(ctrl(dut).dco_en.value) == 0 and S(dut) == 0 and locked(dut) == 0 and int(dut.uio_out.value) & 0x7F == 0
    dut.rst_n.value = 1
    rec("T8e reset mid-run", ok, f"S={S(dut)}")

    print("\n%-28s %-5s %10s  %s" % ("test", "res", "sim_us", "info"))
    for n, o, i, t in RESULTS:
        print("%-28s %-5s %10.1f  %s" % (n, "PASS" if o else "FAIL", t, i))
    assert all(o for _, o, _, _ in RESULTS), "some tests failed"


# ---------------------------------------------------------------------------------------------
# R1-06 / R1-07: BIST fail paths with injected counts, and the gate length for every window.
# The ring is switched off by forcing the testbench-side wire user_project.dco_en to 0 (the
# controller's own register is untouched), so no pre16 edge occurs and the FSM runs at full
# speed; the count the controller reads is forced on its input port u_ctrl.cnt to a scripted
# value per speed code S. Nothing under src/ is changed.
# ---------------------------------------------------------------------------------------------
async def inject_run(dut, seq, wsel=0):
    """Run one BIST sweep with count seq[S] injected for S = 0..47; return (done, pass, byte dict)."""
    c = ctrl(dut)
    dut.user_project.dco_en.value = Force(0)

    async def feeder():
        while True:
            await RisingEdge(dut.clk)
            s = int(c.S.value)
            c.cnt.value = Force(seq[s] if s < 48 else 0)

    await start(dut, ui=0, clk=False)
    fd = cocotb.start_soon(feeder())
    dut.uio_in.value = uio(1, 1, wsel)
    for _ in range(300):
        await ClockCycles(dut.clk, 100)
        if done(dut):
            break
    rd = {}
    for k in range(6):
        dut.ui_in.value = k
        await ClockCycles(dut.clk, 6)
        rd[k] = int(dut.uo_out.value)
    fd.cancel()
    dut.uio_in.value = uio(1, 0, wsel)
    await ClockCycles(dut.clk, 5)
    return done(dut), passed(dut), rd


def lin(lo, hi):
    """48 non-decreasing integer counts from lo (S = 0) to hi (S = 47)."""
    return [lo + (hi - lo) * s // 47 for s in range(48)]


@cocotb.test(skip=GL)
async def test_bist_inject(dut):
    cocotb.start_soon(Clock(dut.clk, 100, unit="ns").start())
    res = []

    def chk(name, ok, info=""):
        res.append((name, ok, info))
        rec(name, ok, info)

    def mm(rd):
        return rd[1] | (rd[2] << 8), rd[3] | (rd[4] << 8)

    try:
        # (a) threshold: max exactly 2.5 x min passes, one count less fails (integers)
        for tag, mn, mx, want in (("2.5 x (1000, 2500)", 1000, 2500, 1), ("2.5 x - 1 (1000, 2499)", 1000, 2499, 0),
                                  ("2.5 x (1001, 2503 = ceil)", 1001, 2503, 1), ("below (1001, 2502)", 1001, 2502, 0)):
            d, p, rd = await inject_run(dut, lin(mn, mx))
            m1, m2 = mm(rd)
            chk(f"B1 threshold {tag}", d == 1 and p == want and rd[5] == 0 and (m1, m2) == (mn, mx) and rd[0] == (0xE0 if want else 0xA0),
                f"done={d} pass={p} min={m1} max={m2} viol={rd[5]} b0={rd[0]:#x}")
        # (b) violations: a drop of 2 counts is one violation (pass = 0), a drop of 1 is none, three drops give 3
        base = lin(1000, 4000)
        s = list(base); s[20] = s[19] - 2
        d, p, rd = await inject_run(dut, s)
        chk("B2 one drop of 2 -> viol 1, pass 0", d == 1 and rd[5] == 1 and p == 0, f"done={d} pass={p} viol={rd[5]} b0={rd[0]:#x}")
        s = list(base); s[20] = s[19] - 1
        d, p, rd = await inject_run(dut, s)
        chk("B2 drop of 1 -> viol 0, pass 1", d == 1 and rd[5] == 0 and p == 1, f"done={d} pass={p} viol={rd[5]}")
        s = list(base)
        for k in (10, 25, 40): s[k] = s[k - 1] - 7
        d, p, rd = await inject_run(dut, s)
        chk("B2 three drops -> viol 3, pass 0", d == 1 and rd[5] == 3 and p == 0, f"done={d} pass={p} viol={rd[5]}")
        # (c) a zero count: osc_ok = 0 and pass = 0 (byte 0 = done only), min = 0
        s = list(base); s[30] = 0
        d, p, rd = await inject_run(dut, s)
        m1, m2 = mm(rd)
        chk("B3 zero count -> osc_ok 0, pass 0", d == 1 and p == 0 and rd[0] == 0x80 and m1 == 0, f"done={d} pass={p} b0={rd[0]:#x} min={m1} max={m2}")
        # (d) min and max registers hold the injected extremes (interior positions, distinct bytes)
        s = lin(5000, 9000); s[17] = 0xBEEF; s[33] = 0x0123
        d, p, rd = await inject_run(dut, s)
        m1, m2 = mm(rd)
        chk("B4 min/max extremes", d == 1 and (m1, m2) == (0x0123, 0xBEEF), f"min={m1:#x} max={m2:#x}")
        # a sweep with all counts equal: ratio 1 fails
        d, p, rd = await inject_run(dut, [1234] * 48)
        chk("B5 flat counts -> pass 0", d == 1 and p == 0 and rd[5] == 0 and rd[0] == 0xA0, f"pass={p} b0={rd[0]:#x}")
    finally:
        dut.user_project.dco_en.value = Release()
        dut.user_project.u_ctrl.cnt.value = Release()

    print("\n%-44s %-5s  %s" % ("injected-count BIST test", "res", "info"))
    for n, o, i in res:
        print("%-44s %-5s  %s" % (n, "PASS" if o else "FAIL", i))
    assert all(o for _, o, _ in res), "some injected-count checks failed"


@cocotb.test(skip=GL)
async def test_window_gate(dut):
    """R1-07: the counter gate is high for exactly W clk cycles for every window select (ring off)."""
    cocotb.start_soon(Clock(dut.clk, 100, unit="ns").start())
    dut.user_project.dco_en.value = Force(0)
    res = []
    try:
        for wsel, W in ((0, 256), (1, 1024), (2, 4096), (3, 16384)):
            await start(dut, ui=36, clk=False)
            dut.uio_in.value = uio(0, 1, wsel)
            n = 0
            seen = False
            for _ in range(W + 400):
                await RisingEdge(dut.clk)
                g = int(dut.user_project.gate.value)
                if g:
                    n += 1
                    seen = True
                elif seen:
                    break
            dut.uio_in.value = uio(0, 0, wsel)
            await ClockCycles(dut.clk, 5)
            res.append((f"R1-07 gate length wsel={wsel}", n == W, f"gate high {n} clk cycles, expected {W}"))
            rec(*res[-1])
    finally:
        dut.user_project.dco_en.value = Release()
    assert all(o for _, o, _ in res), "gate length mismatch"


# ---------------------------------------------------------------------------------------------
# N16 (R1-11, R1-12): controller-protocol tests with the same testbench-side force method as N15.
# The ring is switched off (forced ring feedback u_dco.fb = 0 breaks the loop; the controller's dco_en stays real and observable) and the
# count the controller reads is forced on u_ctrl.cnt, so every test runs in well under a second.
# Each test releases both forces in a finally block. All are skipped at gate level (hierarchical force).
# ---------------------------------------------------------------------------------------------
def n16_feed(dut, fn):
    """Coroutine factory: every clk edge force u_ctrl.cnt to fn(S)."""
    c = ctrl(dut)

    async def feeder():
        while True:
            await RisingEdge(dut.clk)
            c.cnt.value = Force(fn(int(c.S.value)))
    return feeder()


def n16_release(dut):
    dut.user_project.u_dco.fb.value = Release()
    ctrl(dut).cnt.value = Release()


def n16_report(title, res):
    print("\n%-52s %-5s  %s" % (title, "res", "info"))
    for n, o, i in res:
        print("%-52s %-5s  %s" % (n, "PASS" if o else "FAIL", i))
    assert all(o for _, o, _ in res), f"{title}: some checks failed"


@cocotb.test(skip=GL)
async def n16_t3_pause_every_turn_on(dut):
    """R1-11: pause (dco_en low >= 4 clk before every turn-on, >= 4 after every S/tap write) and gate
    opening exactly 2 clk after dco_en, on EVERY turn-on, including locked re-measurements with S unchanged."""
    cocotb.start_soon(Clock(dut.clk, 100, unit="ns").start())
    c = ctrl(dut)
    res = []
    dut.user_project.u_dco.fb.value = Force(0)
    try:
        await start(dut, ui=36, clk=False)
        # count 100 < T = 144 until S = 27 (S rises 24 -> 27), then count = T: locks, S then stays unchanged
        fd = cocotb.start_soon(n16_feed(dut, lambda s: 144 if s >= 27 else 100))
        ev, bad = [], []
        st = dict(n=0, low=0, prev_s=None, prev_en=0, prev_g=0, chg_n=None, chg_low=None, last_rise=None, s_at_rise=None)

        async def mon():
            while True:
                await RisingEdge(dut.clk)
                st["n"] += 1
                n = st["n"]
                en, g = int(c.dco_en.value), int(c.gate.value)
                s = (int(c.sel_tap.value), int(c.sel_fine.value))
                if st["prev_s"] is not None and s != st["prev_s"]:
                    if en or st["low"] < 4:
                        bad.append(f"S/tap change n={n} dco_en={en} low_before={st['low']}")
                    st["chg_n"], st["chg_low"] = n, st["low"]
                st["prev_s"] = s
                if en and not st["prev_en"]:
                    changed = st["chg_n"] is not None and (st["last_rise"] is None or st["chg_n"] > st["last_rise"])
                    since = (n - st["chg_n"]) if st["chg_n"] is not None else None
                    ev.append(dict(n=n, S=int(c.S.value), changed=changed, low=st["low"], since=since if changed else None, gate=None))
                    st["last_rise"] = n
                if g and not st["prev_g"] and ev:
                    ev[-1]["gate"] = n - ev[-1]["n"]
                st["prev_en"], st["prev_g"] = en, g
                st["low"] = 0 if en else st["low"] + 1
        m = cocotb.start_soon(mon())
        dut.uio_in.value = uio(0, 1, 0)
        await ClockCycles(dut.clk, 3600)
        m.cancel()
        fd.cancel()
        print("\nturn-ons (clk cycle index n, speed code, S changed since last turn-on, dco_en low before, S-write to turn-on, gate delay):")
        for e in ev:
            print(f"  n={e['n']:5d} S={e['S']:2d} changed={int(e['changed'])} low_before={e['low']:3d} since_write={e['since']} gate_delay={e['gate']}")
        ch = [e for e in ev if e["changed"]]
        un = [e for e in ev if not e["changed"]]
        res.append(("N16-2a coverage: >= 3 turn-ons with S change, >= 4 with S unchanged", len(ch) >= 3 and len(un) >= 4,
                    f"turn-ons={len(ev)} changed={len(ch)} unchanged={len(un)}"))
        res.append(("N16-2a every turn-on: dco_en low >= 4 clk before", bool(ev) and all(e["low"] >= 4 for e in ev),
                    f"min over all={min((e['low'] for e in ev), default=None)} min unchanged={min((e['low'] for e in un), default=None)}"))
        res.append(("N16-2a after an S/tap write: >= 4 clk before turn-on", bool(ch) and all(e["since"] >= 4 for e in ch),
                    f"min={min((e['since'] for e in ch), default=None)}"))
        res.append(("N16-2a S/tap written only with dco_en low >= 4 clk", not bad, f"violations={len(bad)} {bad[:2]}"))
        res.append(("N16-2a gate opens exactly 2 clk after dco_en, all turn-ons", bool(ev) and all(e["gate"] == 2 for e in ev),
                    f"gate delays={sorted(set(e['gate'] for e in ev))}"))
    finally:
        n16_release(dut)
    n16_report("N16 T3 pause rule on every turn-on", res)


@cocotb.test(skip=GL)
async def n16_t8b_abort_mid_bist(dut):
    """R1-12 T8b: abort of a BIST run that started after a passing run; the abort branch is the only thing that
    stops the sweep (run held low, no new rising edge), and abort has priority over the FIN state."""
    cocotb.start_soon(Clock(dut.clk, 100, unit="ns").start())
    c = ctrl(dut)
    res = []
    seq = lin(2000, 9000)
    dut.user_project.u_dco.fb.value = Force(0)

    def regs():
        return (f"done={done(dut)} pass={passed(dut)} st={int(c.st.value)} gate={int(c.gate.value)} cnt_clr_n={int(c.cnt_clr_n.value)} "
                f"dco_en={int(c.dco_en.value)} osc_ok={int(c.osc_ok.value)} min={int(c.bmin.value)} max={int(c.bmax.value)} viol={int(c.viol.value)}")
    try:
        # Phase A: passing run, then a second run, aborted mid-sweep, run held low afterwards
        await start(dut, ui=0, clk=False)
        fd = cocotb.start_soon(n16_feed(dut, lambda s: seq[s] if s < 48 else 0))
        dut.uio_in.value = uio(1, 1, 0)
        for _ in range(300):
            await ClockCycles(dut.clk, 100)
            if done(dut):
                break
        p1 = (done(dut), passed(dut))
        dut.uio_in.value = uio(1, 0, 0)
        await ClockCycles(dut.clk, 20)
        persist = (done(dut), passed(dut))
        dut.uio_in.value = uio(1, 1, 0)           # second run rising edge
        await ClockCycles(dut.clk, 1500)
        mid = regs()
        mid_ok = done(dut) == 0 and passed(dut) == 0 and int(c.st.value) != 0
        dut.uio_in.value = uio(1, 0, 0)           # abort, run held low from here on
        await ClockCycles(dut.clk, 8)
        after = regs()
        res.append(("N16-2b first run passes, results persist with run low", p1 == (1, 1) and persist == (1, 1), f"after run {p1}, run low {persist}"))
        res.append(("N16-2b second run is mid-sweep before the abort", mid_ok, mid))
        ok = done(dut) == 0 and passed(dut) == 0 and int(c.st.value) == 0 and int(c.gate.value) == 0 and int(c.cnt_clr_n.value) == 0 and int(c.dco_en.value) == 0
        res.append(("N16-2b abort: done 0, pass 0, FSM idle, gate 0, cnt_clr_n 0, dco_en 0", ok, after))
        stay = True
        for _ in range(170):                      # 17000 clk > one full sweep (~13400): a surviving FSM would finish and set done
            await ClockCycles(dut.clk, 100)
            stay &= done(dut) == 0 and passed(dut) == 0 and int(c.st.value) == 0
        res.append(("N16-2b run held low for 17000 clk: sweep does not resume or finish", stay, regs()))
        fd.cancel()
        # Phase B: abort timed to every cycle around the FIN state. FIN seen with run_eff = 1 executes (done = 1),
        # FIN seen with run_eff = 0 is an abort (done must stay 0).
        outcomes = []
        for d in range(0, 6):
            await start(dut, ui=0, clk=False)
            fd = cocotb.start_soon(n16_feed(dut, lambda s: seq[s] if s < 48 else 0))
            dut.uio_in.value = uio(1, 1, 0)
            for _ in range(40000):
                await FallingEdge(dut.clk)
                if int(c.st.value) == 8 and int(c.S.value) == 47 and int(c.pc.value) == 0:
                    break
            fin_run = None
            for i in range(16):
                if i == d:
                    dut.uio_in.value = uio(1, 0, 0)
                if i:
                    await FallingEdge(dut.clk)
                if int(c.st.value) == 10:
                    fin_run = int(c.run_eff.value)
            want = 1 if fin_run == 1 else 0
            ok = done(dut) == want and passed(dut) == want
            outcomes.append((d, fin_run, done(dut), passed(dut), want, ok))
            fd.cancel()
        print("\nabort timing sweep (write run=0 d clk after the first TAIL cycle of S=47): d, run_eff in FIN (None = FIN not reached), done, pass, expected, ok")
        for o in outcomes:
            print("  ", o)
        res.append(("N16-2b abort timing d=0..5: done/pass = 1 only if FIN executed with run high", all(o[5] for o in outcomes), str([o[:5] for o in outcomes])))
        res.append(("N16-2b sweep covers an abort in the FIN cycle (FIN seen with run_eff = 0)", any(o[1] == 0 for o in outcomes), "d with run_eff 0 in FIN: " + str([o[0] for o in outcomes if o[1] == 0])))
    finally:
        n16_release(dut)
    n16_report("N16 T8b abort mid-BIST", res)


@cocotb.test(skip=GL)
async def n16_t8d_abort_after_lock(dut):
    """R1-12 T8d: locked is shown high before the abort; after run goes low locked = 0 and uio_out[4] = 0."""
    cocotb.start_soon(Clock(dut.clk, 100, unit="ns").start())
    c = ctrl(dut)
    res = []
    dut.user_project.u_dco.fb.value = Force(0)
    try:
        await start(dut, ui=36, clk=False)
        fd = cocotb.start_soon(n16_feed(dut, lambda s: 144))      # count = T = 4 x 36 every time: locks at once
        dut.uio_in.value = uio(0, 1, 0)
        lk = False
        for _ in range(300):
            await ClockCycles(dut.clk, 10)
            if locked(dut):
                lk = True
                break
        await ClockCycles(dut.clk, 700)                            # stays locked over further measurements
        before = (locked(dut), (int(dut.uio_out.value) >> 4) & 1, int(c.locked_r.value), S(dut))
        for _ in range(400):                                       # abort in the middle of a measurement
            await RisingEdge(dut.clk)
            if int(c.st.value) == 6:
                break
        st_at = int(c.st.value)
        dut.uio_in.value = uio(0, 0, 0)
        await ClockCycles(dut.clk, 6)
        after = (locked(dut), (int(dut.uio_out.value) >> 4) & 1, int(c.locked_r.value), S(dut))
        await ClockCycles(dut.clk, 300)
        later = (locked(dut), (int(dut.uio_out.value) >> 4) & 1, int(c.st.value))
        fd.cancel()
        res.append(("N16-2c locked high before abort (and in a measurement)", lk and before[:3] == (1, 1, 1) and st_at == 6,
                    f"locked={before[0]} uio_out[4]={before[1]} locked_r={before[2]} S={before[3]} st={st_at}"))
        res.append(("N16-2c after abort: locked 0, uio_out[4] 0, S held", after[:3] == (0, 0, 0) and after[3] == before[3],
                    f"locked={after[0]} uio_out[4]={after[1]} locked_r={after[2]} S={after[3]}"))
        res.append(("N16-2c run held low 300 clk: stays 0 and idle", later == (0, 0, 0), f"locked={later[0]} uio_out[4]={later[1]} st={later[2]}"))
    finally:
        n16_release(dut)
    n16_report("N16 T8d abort mid-FLL after lock", res)


@cocotb.test(skip=GL)
async def n16_g3_byte_mux_latched_mode(dut):
    """R1-12 G3: the byte shown on uo_out follows the mode latched at the run rising edge, not the live mode input."""
    cocotb.start_soon(Clock(dut.clk, 100, unit="ns").start())
    c = ctrl(dut)
    res = []
    seq = lin(0x0123, 0xBEEF)                                       # monotonic: pass, min 0x0123, max 0xBEEF, no violation
    dut.user_project.u_dco.fb.value = Force(0)

    async def byte(k):
        dut.ui_in.value = k
        await ClockCycles(dut.clk, 6)
        return int(dut.uo_out.value)
    try:
        await start(dut, ui=0, mode=0, clk=False)
        fd = cocotb.start_soon(n16_feed(dut, lambda s: seq[s] if s < 48 else 0))
        dut.uio_in.value = uio(1, 1, 0)                              # BIST latched at the run edge
        for _ in range(3000):                                        # mid-measurement, long gate state
            await RisingEdge(dut.clk)
            if int(c.st.value) == 6 and int(c.wcnt.value) > 150 and int(c.S.value) > 3:
                break
        b0, b1 = await byte(0), await byte(1)
        dut.uio_in.value = uio(0, 1, 3)                              # live mode and window inputs change while running
        a0, a1 = await byte(0), await byte(1)
        res.append(("N16-2d running: mode input 1 -> 0 does not change the byte", (a0, a1) == (b0, b1) and int(c.mode_l.value) == 1 and a0 == 0x20,
                    f"byte0 {b0:#x}->{a0:#x} byte1 {b1:#x}->{a1:#x} mode_l={int(c.mode_l.value)}"))
        for _ in range(300):
            await ClockCycles(dut.clk, 100)
            if done(dut):
                break
        res.append(("N16-2d BIST done with live mode input 0", done(dut) == 1 and passed(dut) == 1, f"done={done(dut)} pass={passed(dut)}"))
        want = [0xE0, 0x23, 0x01, 0xEF, 0xBE, 0, 0, 0]
        for tag, u in (("run 1, mode 0, wsel 3", uio(0, 1, 3)), ("idle, mode 1", uio(1, 0, 0)), ("idle, mode 0", uio(0, 0, 0)), ("idle, mode 1, wsel 2", uio(1, 0, 2))):
            dut.uio_in.value = u
            await ClockCycles(dut.clk, 5)
            got = [await byte(k) for k in range(8)]
            res.append((f"N16-2d bytes 0..7 in {tag}: 0xE0, min 0x0123, max 0xBEEF, viol 0, 6/7 = 0", got == want, " ".join(f"{g:#04x}" for g in got)))
        # FLL latched mode 0: a live mode input of 1 does not select the BIST byte view
        dut.uio_in.value = uio(0, 0, 0)
        await ClockCycles(dut.clk, 5)
        dut.uio_in.value = uio(0, 1, 0)                              # new run edge latches mode 0
        for _ in range(400):
            await RisingEdge(dut.clk)
            if int(c.S.value) == 24:
                break
        dut.uio_in.value = uio(1, 1, 0)
        await ClockCycles(dut.clk, 6)
        run_view = int(dut.uo_out.value)
        dut.uio_in.value = uio(1, 0, 0)
        await ClockCycles(dut.clk, 6)
        idle_view = int(dut.uo_out.value)
        fd.cancel()
        res.append(("N16-2d FLL latched: mode input 1 shows {00,S} = 24, running and after abort", run_view == 24 and idle_view == 24 and int(c.mode_l.value) == 0,
                    f"running uo={run_view} idle uo={idle_view} mode_l={int(c.mode_l.value)}"))
    finally:
        n16_release(dut)
    n16_report("N16 G3 byte mux follows latched mode", res)


@cocotb.test(skip=not GL)
async def test_gl_notice(dut):
    dut._log.info(f"SKIPPED in gate-level mode (T2 to T8, FLL/BIST/window tests): {GL_REASON}")


@cocotb.test(skip=not GL)
async def test_gl_safe(dut):
    """Gate-level safe tests: run is never set to 1, so the ring never starts."""
    res = []

    def chk(name, ok, info=""):
        res.append((name, ok, info))
        dut._log.info(f"{name}: {'PASS' if ok else 'FAIL'} {info}")

    def defined(sig):
        v = str(sig.value).lower()
        return "x" not in v and "z" not in v

    # G1 reset state, uio_oe, outputs defined
    await start(dut, ui=36)
    ok = int(dut.uio_oe.value) == 0xF0 and defined(dut.uo_out) and defined(dut.uio_out)
    ok = ok and int(dut.uo_out.value) == 0 and (int(dut.uio_out.value) & 0x7F) == 0
    chk("G1 reset state", ok, f"uio_oe={int(dut.uio_oe.value):#x} uo={dut.uo_out.value} uio_out={dut.uio_out.value}")

    # G2 ena = 0 and run = 0: pre16 constant
    dut.ena.value = 0
    dut.uio_in.value = uio(0, 0, 0)
    await ClockCycles(dut.clk, 5)
    seen = set()
    for _ in range(300):
        await ClockCycles(dut.clk, 1)
        seen.add(str(dut.uio_out.value)[0])
    dut.ena.value = 1
    chk("G2 ena=0, run=0: pre16 constant", len(seen) == 1 and "x" not in seen, f"values seen on uio_out[7]={sorted(seen)}")

    # G3 BIST idle: byte select 6 and 7 read 0 (mode is latched only on a run edge, so uo shows {00,S} = 0)
    dut.uio_in.value = uio(1, 0, 0)
    ok = True
    for k in (6, 7):
        dut.ui_in.value = k
        await ClockCycles(dut.clk, 6)
        ok &= int(dut.uo_out.value) == 0
    chk("G3 gate-level idle: uo = {00,S} = 0 for ui_in 6,7 (mode not latched; byte mux checked by n16_g3 in RTL)", ok, f"uo={int(dut.uo_out.value)}")

    # G4 rst_n behaviour with run = 0: outputs 0 and uio_oe unchanged while in reset, and after release
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)
    ok = int(dut.uo_out.value) == 0 and (int(dut.uio_out.value) & 0x7F) == 0 and int(dut.uio_oe.value) == 0xF0
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)
    ok = ok and int(dut.uo_out.value) == 0 and defined(dut.uio_out)
    chk("G4 rst_n behaviour", ok, f"uo={int(dut.uo_out.value)} uio_oe={int(dut.uio_oe.value):#x}")

    print("\n%-36s %-5s  %s" % ("gate-level test", "res", "info"))
    for n, o, i in res:
        print("%-36s %-5s  %s" % (n, "PASS" if o else "FAIL", i))
    assert all(o for _, o, _ in res), "some gate-level tests failed"
