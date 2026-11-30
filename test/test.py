# SPDX-License-Identifier: Apache-2.0
# RTL tests T1..T8 for tt_um_ttgf_dco. clk = 10 MHz, W = 256 unless stated.
import os
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, FallingEdge, Timer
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
    chk("G3 byte select 6,7 = 0 in idle", ok, f"uo={int(dut.uo_out.value)}")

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
