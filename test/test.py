import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer
from cocotb.utils import get_sim_time

HALF_BIT = 50  # ns, so SCLK runs at 10 MHz


def settings_bits(pattern, wild=(0, 0, 0, 0), n=1, repeat=0, mode=0, clear=0):
    """The 80-bit load, in the order from rule C1. First bit first."""
    full = list(pattern) + [random.randrange(256) for _ in range(4 - len(pattern))]
    fields = [(b, 8) for b in full] + [(b, 8) for b in wild]
    fields += [(n, 8), (len(pattern) - 1, 2)]
    fields += [(mode, 2), (repeat, 1), (clear, 1), (0, 2)]
    return [(value >> i) & 1 for value, size in fields for i in range(size - 1, -1, -1)]


PATTERN = [0x03, 0x00, 0x10, 0x00]
WILD = [0, 0, 0, 0xFF]


class Bus:
    """Drives the watched SPI pins and records what the chip reports."""

    def __init__(self, dut):
        self.dut = dut
        self.received = []
        self.rises = 0
        self.arm = 0
        self.learn = 0
        self.set_pins = 0b100  # SET_CS_N idles high
        self.levels = (0, 0, 1)
        self.fires = []  # (start time, length) of each TRIG pulse, in ns
        self.last_edge = 0  # when SCLK last rose

    def pins(self, sclk, data, cs_n):
        self.levels = (sclk, data, cs_n)
        self.dut.ui_in.value = (
            sclk | (data << 1) | (cs_n << 2) | (self.set_pins << 3)
            | (self.arm << 6) | (self.learn << 7)
        )

    async def load_bits(
        self, bits, low_ns=HALF_BIT, high_ns=HALF_BIT,
        pre_cs_ns=None, post_cs_ns=200
    ):
        """Send bits to the settings port. Returns the bits that came out.

        low_ns/high_ns independently control the low and high SCLK phases.
        pre_cs_ns controls the delay before asserting SET_CS_N; post_cs_ns
        controls the high-CS interval after the load.
        """
        out = []

        async def step(set_clk, set_data, set_cs_n, wait):
            self.set_pins = set_clk | (set_data << 1) | (set_cs_n << 2)
            self.pins(*self.levels)
            await Timer(wait, unit="ns")

        if pre_cs_ns is None:
            pre_cs_ns = random.randint(1, 40)
        await Timer(pre_cs_ns, unit="ns")
        await step(0, 0, 0, 100)
        for bit in bits:
            await step(0, bit, 0, low_ns)
            out.append((int(self.dut.uo_out.value) >> 4) & 1)
            await step(1, bit, 0, high_ns)
        await step(0, 0, 0, low_ns)
        await step(0, 0, 1, post_cs_ns)
        return out

    async def load(
        self, pattern, wild=(0, 0, 0, 0), n=1, repeat=0, mode=0,
        clear=0, low_ns=HALF_BIT, high_ns=HALF_BIT,
        pre_cs_ns=None, post_cs_ns=200
    ):
        bits = settings_bits(pattern, wild, n, repeat, mode, clear)
        return await self.load_bits(
            bits, low_ns, high_ns, pre_cs_ns, post_cs_ns
        )

    async def set_learn(self, level):
        self.learn = level
        self.pins(*self.levels)
        await Timer(100, unit="ns")

    async def teach(self, commands):
        await self.set_learn(1)
        for command in commands:
            await self.send([command])
        await self.set_learn(0)

    async def count_fires(self, message):
        """Send a message and return how many times TRIG fired."""
        self.fires.clear()
        await self.send(message)
        return len(self.fires)

    async def press_arm(self):
        for level in (1, 0):
            self.arm = level
            self.pins(*self.levels)
            await Timer(100, unit="ns")

    @property
    def armed(self):
        return (int(self.dut.uo_out.value) >> 1) & 1

    async def start(self):
        cocotb.start_soon(Clock(self.dut.clk, 20, unit="ns").start())
        self.dut.ena.value = 1
        self.dut.uio_in.value = 0
        self.pins(0, 0, 1)
        self.dut.rst_n.value = 0
        await ClockCycles(self.dut.clk, 5)
        await FallingEdge(self.dut.clk)
        self.dut.rst_n.value = 1
        cocotb.start_soon(self.watch())
        cocotb.start_soon(self.watch_trig())
        await ClockCycles(self.dut.clk, 5)

    async def watch(self):
        while True:
            await FallingEdge(self.dut.clk)
            out = int(self.dut.uo_out.value)
            if out & 0x40:
                self.rises += 1
            if out & 0x80:
                self.received.append(int(self.dut.uio_out.value))

    async def watch_trig(self):
        high_since = None
        while True:
            await FallingEdge(self.dut.clk)
            trig = int(self.dut.uo_out.value) & 1
            now = get_sim_time("ns") - 10  # it changed at the rising edge
            if trig and high_since is None:
                high_since = now
            elif not trig and high_since is not None:
                self.fires.append((high_since, now - high_since))
                high_since = None

    async def send_bits(
        self, bits, idle=0, cs_n=0, low_ns=HALF_BIT, high_ns=HALF_BIT
    ):
        """Send one message. idle=0 is SPI mode 0, idle=1 is mode 3."""
        await Timer(random.randint(1, 40), unit="ns")  # not lined up with clk
        self.pins(idle, 0, 1)  # settle SCLK at its idle level first
        await Timer(100, unit="ns")
        self.pins(idle, 0, cs_n)
        await Timer(100, unit="ns")
        for bit in bits:
            self.pins(0, bit, cs_n)
            await Timer(low_ns, unit="ns")
            self.pins(1, bit, cs_n)
            self.last_edge = get_sim_time("ns")
            await Timer(high_ns, unit="ns")
        self.pins(idle, 0, cs_n)
        await Timer(high_ns, unit="ns")
        self.pins(idle, 0, 1)
        await Timer(200, unit="ns")

    async def send(self, data, idle=0, low_ns=HALF_BIT, high_ns=HALF_BIT):
        bits = [(byte >> i) & 1 for byte in data for i in range(7, -1, -1)]
        await self.send_bits(bits, idle, low_ns=low_ns, high_ns=high_ns)

    async def reset(self):
        """Assert reset long enough to clear synchronous and asynchronous state."""
        self.dut.rst_n.value = 0
        await ClockCycles(self.dut.clk, 5)
        await FallingEdge(self.dut.clk)
        self.dut.rst_n.value = 1
        await ClockCycles(self.dut.clk, 2)

    @property
    def seen(self):
        # A5: SEEN is exposed on uo_out[2].
        return (int(self.dut.uo_out.value) >> 2) & 1


@cocotb.test()
async def test_1_sclk_rise(dut):
    """Part 1: exactly one pulse per rising SCLK edge."""
    bus = Bus(dut)
    await bus.start()
    await bus.send_bits([1, 0, 1, 1, 0])
    assert bus.rises == 5, f"expected 5 pulses, got {bus.rises}"


@cocotb.test()
async def test_2_one_byte(dut):
    """M2, M4: one byte, highest bit first."""
    bus = Bus(dut)
    await bus.start()
    await bus.send([0xB2])
    assert bus.received == [0xB2], f"got {[hex(b) for b in bus.received]}"


@cocotb.test()
async def test_3_unfinished_byte(dut):
    """M3: a half byte is dropped and doesn't spill into the next message."""
    bus = Bus(dut)
    await bus.start()
    await bus.send([0x5A])
    await bus.send_bits([1, 1, 1, 1])
    assert bus.received == [0x5A], "a half byte was reported"
    assert int(dut.uio_out.value) == 0x5A, "LAST_BYTE changed"
    await bus.send([0x3C])
    assert bus.received == [0x5A, 0x3C], "leftover bits spilled over"


@cocotb.test()
async def test_4_ignores_other_chips(dut):
    """M1: clocks while CS_N is high belong to someone else."""
    bus = Bus(dut)
    await bus.start()
    await bus.send_bits([1] * 8, cs_n=1)
    assert bus.received == [], "read a byte while CS_N was high"
    await bus.send([0x81])
    assert bus.received == [0x81]


@cocotb.test()
async def test_5_random(dut):
    """200 random messages at 10 MHz, in modes 0 and 3."""
    bus = Bus(dut)
    await bus.start()
    expected = []
    for _ in range(200):
        message = [random.randrange(256) for _ in range(random.randint(1, 6))]
        await bus.send(message, idle=random.randint(0, 1))
        expected += message
    assert bus.received == expected


# ---- Whole chip, with the pattern 03 00 10 ?? ----


@cocotb.test()
async def test_6_fires_on_pattern(dut):
    """A4, P1: fires once on a match, then disarms."""
    bus = Bus(dut)
    await bus.start()
    await bus.load(PATTERN, WILD)
    await bus.send([0x03, 0x00, 0x10, 0x55])
    assert len(bus.fires) == 0, "fired without being armed"
    await bus.press_arm()
    assert bus.armed == 1, "ARM did not arm the chip"
    await bus.send([0x03, 0x00, 0x11, 0x55])
    assert len(bus.fires) == 0, "fired on the wrong message"
    await bus.send([0x03, 0x00, 0x10, 0xA7, 0x12])
    assert len(bus.fires) == 1, f"expected 1 pulse, got {len(bus.fires)}"
    assert bus.armed == 0, "one-shot should disarm after firing"
    await bus.send([0x03, 0x00, 0x10, 0x00])
    assert len(bus.fires) == 1, "fired again after disarming"


@cocotb.test()
async def test_7_pulse_timing(dut):
    """S3: within 120 ns of the last bit, and 100 ns long."""
    bus = Bus(dut)
    await bus.start()
    await bus.load(PATTERN, WILD)
    for _ in range(50):
        await bus.press_arm()
        await bus.send([0x03, 0x00, 0x10, 0xFF])
        assert bus.fires, "never fired"
        start, length = bus.fires.pop()
        delay = start - bus.last_edge
        assert 0 < delay <= 120, f"TRIG came {delay} ns after the last bit"
        assert length == 100, f"TRIG was {length} ns long"


@cocotb.test()
async def test_8_arm_mid_message(dut):
    """A2: arming partway through a message waits for the next one."""
    bus = Bus(dut)
    await bus.start()
    await bus.load(PATTERN, WILD)
    sending = cocotb.start_soon(bus.send([0x03, 0x00, 0x10, 0x55]))
    await Timer(1500, unit="ns")
    await bus.press_arm()
    await sending
    assert len(bus.fires) == 0, "fired on a message it only saw part of"
    assert bus.armed == 1
    await bus.send([0x03, 0x00, 0x10, 0x55])
    assert len(bus.fires) == 1, "missed the next message"


# ---- Settings port ----


@cocotb.test()
async def test_9_needs_a_load(dut):
    """C2, C4: can't arm after reset until settings are loaded."""
    bus = Bus(dut)
    await bus.start()
    await bus.press_arm()
    assert bus.armed == 0, "armed with no settings"
    await bus.load([0x9F])
    assert bus.armed == 0, "loading should not arm the chip by itself"
    await bus.press_arm()
    assert bus.armed == 1, "should arm after a good load"
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await bus.press_arm()
    assert bus.armed == 0, "reset should clear the settings"


@cocotb.test()
async def test_10_wrong_length(dut):
    """C2: only a load of exactly 80 bits counts."""
    bus = Bus(dut)
    await bus.start()
    good = settings_bits([0x9F])
    for length in (1, 50, 79, 81, 160, 208):
        await bus.load_bits((good * 3)[:length])
        await bus.press_arm()
        assert bus.armed == 0, f"armed after a {length}-bit load"
        await bus.load_bits(good)
        await bus.press_arm()
        assert bus.armed == 1, f"a good load should work after a {length}-bit one"


@cocotb.test()
async def test_11_loading_disarms(dut):
    """A1, A6: a load disarms, and ARM is ignored during it."""
    bus = Bus(dut)
    await bus.start()
    await bus.load([0x9F])
    await bus.press_arm()
    assert bus.armed == 1
    loading = cocotb.start_soon(bus.load([0x9F]))
    await Timer(2000, unit="ns")
    assert bus.armed == 0, "loading should disarm"
    await bus.press_arm()
    assert bus.armed == 0, "ARM should be ignored during a load"
    await loading
    assert bus.armed == 0, "should stay disarmed after the load"
    await bus.send([0x9F])
    assert len(bus.fires) == 0


@cocotb.test()
async def test_12_readback(dut):
    """C3: the old settings come out while new ones go in."""
    bus = Bus(dut)
    await bus.start()
    old = [0] * 80
    for _ in range(20):
        new = [random.randint(0, 1) for _ in range(80)]
        assert await bus.load_bits(new) == old, "wrong bits on SET_OUT"
        old = new


@cocotb.test()
async def test_13_random_settings(dut):
    """C1: every setting lands in the right place."""
    bus = Bus(dut)
    await bus.start()
    hits = 0
    for _ in range(150):
        length = random.randint(1, 4)
        pattern = [random.randrange(256) for _ in range(length)]
        wild = [random.choice([0, 0xFF, random.randrange(256)]) for _ in range(4)]
        n, repeat = random.randint(1, 3), random.randint(0, 1)
        await bus.load(pattern, wild, n, repeat)
        await bus.press_arm()
        bus.fires.clear()
        matches = expected = 0
        for _ in range(8):
            message = [p ^ (random.randrange(256) & w) for p, w in zip(pattern, wild)]
            if random.random() < 0.3:
                message[random.randrange(length)] ^= 1 << random.randrange(8)
            message += [random.randrange(256)] * random.randint(0, 1)
            await bus.send(message)
            if all((m ^ p) & ~w & 0xFF == 0 for m, p, w in zip(message, pattern, wild)):
                matches += 1
                expected = matches // n if repeat else min(matches // n, 1)
            assert len(bus.fires) == expected, (
                f"pattern {bytes(pattern).hex(' ')} wild {bytes(wild[:length]).hex(' ')} "
                f"N={n} repeat={repeat}: expected {expected} pulses, got {len(bus.fires)}"
            )
        hits += expected
    assert hits > 100


# ---- Learning mode ----

PATTERN_MODE, UNSEEN_MODE, BOTH_MODE = 0, 1, 2


@cocotb.test()
async def test_14_unseen(dut):
    """L1, L2: fires on new commands only, and doesn't learn them."""
    bus = Bus(dut)
    await bus.start()
    await bus.teach([0x03, 0x9F])
    await bus.load([0x00], repeat=1, mode=UNSEEN_MODE)
    await bus.press_arm()
    assert await bus.count_fires([0x03, 0x55]) == 0, "fired on a learned command"
    assert await bus.count_fires([0xC7]) == 1, "missed an unseen command"
    assert await bus.count_fires([0xC7]) == 1, "it learned the unseen command"
    assert await bus.count_fires([0x9F]) == 0, "fired on a learned command"


@cocotb.test()
async def test_15_all_commands(dut):
    """L1: every one of the 256 commands has its own memory."""
    bus = Bus(dut)
    await bus.start()
    known = set(random.sample(range(256), 128))
    await bus.teach(random.sample(sorted(known), 128))
    await bus.load([0x00], repeat=1, mode=UNSEEN_MODE)
    await bus.press_arm()
    for command in range(256):
        fires = await bus.count_fires([command])
        assert fires == (command not in known), f"wrong result for {command:#04x}"


@cocotb.test()
async def test_16_learn_disarms(dut):
    """A1, A6: LEARN disarms, and ARM must rise again afterwards."""
    bus = Bus(dut)
    await bus.start()
    await bus.load([0x9F])
    await bus.press_arm()
    assert bus.armed == 1
    await bus.set_learn(1)
    assert (int(dut.uo_out.value) >> 3) & 1 == 1, "LEARNING should be high"
    assert bus.armed == 0, "LEARN should disarm"
    await bus.press_arm()
    assert bus.armed == 0, "ARM should be ignored while learning"
    await bus.set_learn(0)
    assert (int(dut.uo_out.value) >> 3) & 1 == 0, "LEARNING should be low"
    assert bus.armed == 0, "should stay disarmed until ARM rises again"
    await bus.press_arm()
    assert bus.armed == 1


@cocotb.test()
async def test_17_learn_mid_message(dut):
    """A2: LEARN rising mid-message waits for the next message."""
    bus = Bus(dut)
    await bus.start()
    await bus.load([0x00], repeat=1, mode=UNSEEN_MODE)
    # Try many moments, most of them close to the end of the first byte
    for i, wait in enumerate([300, 600] + list(range(980, 1200, 5))):
        sending = cocotb.start_soon(bus.send([i, 0xEE]))
        await Timer(wait, unit="ns")
        await bus.set_learn(1)
        await sending
        await bus.set_learn(0)
        await bus.press_arm()
        assert await bus.count_fires([i]) == 1, "learned from a partly seen message"


@cocotb.test()
async def test_18_memory(dut):
    """L3, C4: memory lasts until a clear setting or a reset."""
    bus = Bus(dut)
    await bus.start()

    async def knows(command):
        await bus.press_arm()
        return await bus.count_fires([command]) == 0

    await bus.teach([0x03])
    await bus.load([0x00], repeat=1, mode=UNSEEN_MODE)
    assert await knows(0x03), "a normal load should keep the memory"
    await bus.teach([0x05])
    assert await knows(0x03) and await knows(0x05), "learning again should add"
    clear = settings_bits([0xFF] * 4, [0xFF] * 4, 255, 1, UNSEEN_MODE, 1)
    await bus.load_bits((clear * 2)[:79])
    await bus.load_bits((clear * 2)[:81])
    await bus.load([0x00], repeat=1, mode=UNSEEN_MODE)
    assert await knows(0x03), "a load of the wrong length must not clear"
    await bus.load([0x00], repeat=1, mode=UNSEEN_MODE, clear=1)
    assert not await knows(0x03) and not await knows(0x05), "clear did not work"
    await bus.teach([0x07])
    assert await knows(0x07), "can't learn after a clear"
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await bus.load([0x00], repeat=1, mode=UNSEEN_MODE)
    assert not await knows(0x07), "reset should empty the memory"


@cocotb.test()
async def test_19_only_commands(dut):
    """L1, M3: learns only the first byte, and only if it finished."""
    bus = Bus(dut)
    await bus.start()
    await bus.set_learn(1)
    await bus.send([0x03, 0x44, 0x55])
    await bus.send_bits([1, 0, 0, 1])
    await bus.send_bits([0, 0, 0, 0, 0, 1, 1, 0], cs_n=1)
    await bus.set_learn(0)
    await bus.load([0x00], repeat=1, mode=UNSEEN_MODE)
    await bus.press_arm()
    for command in range(256):
        fires = await bus.count_fires([command])
        assert fires == (command != 0x03), f"wrong result for {command:#04x}"


@cocotb.test()
async def test_20_modes(dut):
    """C1, A3: each mode uses the right trigger, once per message."""
    bus = Bus(dut)
    await bus.start()
    await bus.teach([0x03])
    pattern_only, unseen_only, neither, both = (
        [0x03, 0x10], [0xC7, 0x10], [0x03, 0x11], [0xD8, 0x10],
    )
    wild = [0xFF, 0, 0, 0]
    for mode, want in ((0, "1101"), (1, "0101"), (2, "1101"), (3, "1101")):
        await bus.load([0x00, 0x10], wild, repeat=1, mode=mode)
        await bus.press_arm()
        got = ""
        for message in (pattern_only, unseen_only, neither, both):
            got += str(await bus.count_fires(message))
        assert got == want, f"mode {mode}: expected {want}, got {got}"
    # One message that is both must count once, so N=2 needs two messages
    await bus.load([0x00, 0x10], wild, n=2, repeat=1, mode=BOTH_MODE)
    await bus.press_arm()
    assert await bus.count_fires(both) == 0, "counted one message twice"
    assert await bus.count_fires(both) == 1


@cocotb.test()
async def test_21_everything(dut):
    """600 random messages with random settings, modes and learning."""
    bus = Bus(dut)
    await bus.start()
    known, total = set(), 0
    for _ in range(60):
        if random.random() < 0.6:
            new = random.sample(range(16), random.randint(1, 5))
            await bus.teach(new)
            known |= set(new)
        clear = random.random() < 0.2
        mode, repeat, n = random.randint(0, 3), random.randint(0, 1), random.randint(1, 3)
        pattern = [random.randrange(16) for _ in range(random.randint(1, 3))]
        await bus.load(pattern, n=n, repeat=repeat, mode=mode, clear=clear)
        if clear:
            known.clear()
        await bus.press_arm()
        count, armed = 0, True
        for _ in range(10):
            message = [random.randrange(16) for _ in range(random.randint(1, 4))]
            if random.random() < 0.4:
                message = pattern + message[:1]
            is_match = message[: len(pattern)] == pattern
            is_new = message[0] not in known
            hit = (is_match and mode != 1) or (is_new and mode != 0)
            want = 0
            if armed and hit:
                count += 1
                if count == n:
                    want, count, armed = 1, 0, bool(repeat)
            got = await bus.count_fires(message)
            assert got == want, (
                f"mode {mode} N={n} repeat={repeat} pattern {bytes(pattern).hex(' ')} "
                f"message {bytes(message).hex(' ')} new={is_new}: expected {want}, got {got}"
            )
            total += want
    assert total > 50


@cocotb.test()
async def test_22_short_gap(dut):
    """M5: messages only 40 ns apart are kept separate."""
    bus = Bus(dut)
    await bus.start()
    await bus.load([0x9F, 0x3A], repeat=1)
    await bus.press_arm()
    bits = [(byte >> i) & 1 for byte in (0x9F, 0x3A) for i in range(7, -1, -1)]
    for _ in range(300):
        bus.pins(0, 0, 0)  # CS_N low: the message starts
        await Timer(random.randint(60, 100), unit="ns")  # vary the clock alignment
        for bit in bits:
            bus.pins(0, bit, 0)
            await Timer(HALF_BIT, unit="ns")
            bus.pins(1, bit, 0)
            await Timer(HALF_BIT, unit="ns")
        bus.pins(0, 0, 0)
        await Timer(HALF_BIT, unit="ns")
        bus.pins(0, 0, 1)  # CS_N high, for only 40 ns
        await Timer(40, unit="ns")
    await Timer(200, unit="ns")
    assert len(bus.fires) == 300, f"300 messages, but {len(bus.fires)} pulses"


# ---- Additional pin-level and boundary coverage ----


@cocotb.test()
async def test_23_unseen_trigger_timing(dut):
    """S3: an unseen-command trigger has the specified delay and pulse width."""
    bus = Bus(dut)
    await bus.start()
    await bus.teach([0x03, 0x9F])
    await bus.load([0x00], repeat=1, mode=UNSEEN_MODE)
    for command in (0xC7, 0xD8, 0xA6, 0x71, 0xE2):
        await bus.press_arm()
        bus.fires.clear()
        await bus.send([command])
        assert len(bus.fires) == 1, f"unseen command {command:#04x} did not trigger"
        start, length = bus.fires[0]
        delay = start - bus.last_edge
        assert 0 < delay <= 120, (
            f"unseen-command TRIG came {delay} ns after the last bit"
        )
        assert length == 100, f"unseen-command TRIG was {length} ns long"


@cocotb.test()
async def test_24_seen_pin(dut):
    """A5: SEEN goes high on the first match, and clears on the next arm."""
    bus = Bus(dut)
    await bus.start()
    await bus.teach([0x03])
    # N=2, so the first match sets SEEN without firing TRIG
    for mode, match, other in ((UNSEEN_MODE, 0xC7, 0x03), (PATTERN_MODE, 0x9F, 0xC7)):
        await bus.load([0x9F], n=2, repeat=1, mode=mode)
        await bus.press_arm()
        bus.fires.clear()
        await bus.send([other])
        assert bus.seen == 0, "SEEN went high without a match"
        await bus.send([match])
        assert bus.seen == 1, "SEEN missed the first match"
        assert len(bus.fires) == 0, "fired on the first match with N=2"
        await bus.send([other])
        assert bus.seen == 1, "SEEN should stay high until the next arm"
        await bus.press_arm()
        assert bus.seen == 0, "arming should clear SEEN"


@cocotb.test()
async def test_25_n_255_through_settings_pins(dut):
    """A3: N=255 is loaded through SET pins and triggers on match 255."""
    bus = Bus(dut)
    await bus.start()
    await bus.load([0xA5], n=255, repeat=0)
    await bus.press_arm()
    for index in range(254):
        await bus.send([0xA5])
        assert len(bus.fires) == 0, f"triggered early at match {index + 1}"
    await bus.send([0xA5])
    assert len(bus.fires) == 1, "N=255 did not trigger on the 255th match"
    assert bus.armed == 0, "one-shot N=255 trigger did not disarm"


@cocotb.test()
async def test_26_n_zero_means_256(dut):
    """A3: the encoded setting 0 represents N=256."""
    bus = Bus(dut)
    await bus.start()
    await bus.load([0xA5], n=0, repeat=0)
    await bus.press_arm()
    for index in range(255):
        await bus.send([0xA5])
        assert len(bus.fires) == 0, f"N=0 triggered early at match {index + 1}"
    await bus.send([0xA5])
    assert len(bus.fires) == 1, "N=0 did not trigger on the 256th match"


@cocotb.test()
async def test_27_all_outputs_low_after_reset(dut):
    """C4: reset takes outputs that were high and sets them all low."""
    bus = Bus(dut)
    await bus.start()
    await bus.load([0xA5], repeat=1)
    await bus.press_arm()
    await bus.send([0xA5])
    # Prove the outputs were high first: ARMED, SEEN and SET_OUT
    assert int(dut.uo_out.value) & 0b10110 == 0b10110, "outputs were not high"
    assert int(dut.uio_out.value) == 0xA5
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 2)
    await FallingEdge(dut.clk)
    assert int(dut.uo_out.value) == 0, f"uo_out = {int(dut.uo_out.value):08b}"
    assert int(dut.uio_out.value) == 0, f"uio_out = {int(dut.uio_out.value):08b}"
    dut.rst_n.value = 1
    # LEARNING can't be high while armed, so check it separately
    await bus.set_learn(1)
    assert int(dut.uo_out.value) & 0b1000, "LEARNING was not high"
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 2)
    await FallingEdge(dut.clk)
    assert int(dut.uo_out.value) == 0, f"uo_out = {int(dut.uo_out.value):08b}"


@cocotb.test()
async def test_28_reset_mid_message(dut):
    """C4, M3: reset mid-message drops it and leaves nothing behind."""
    bus = Bus(dut)
    await bus.start()
    for bits_before_reset in range(1, 16):
        await bus.send([0x5A])
        bus.pins(0, 0, 0)
        await Timer(100, unit="ns")
        for _ in range(bits_before_reset):
            bus.pins(0, 1, 0)
            await Timer(HALF_BIT, unit="ns")
            bus.pins(1, 1, 0)
            await Timer(HALF_BIT, unit="ns")
        dut.rst_n.value = 0
        await ClockCycles(dut.clk, 5)
        await FallingEdge(dut.clk)
        # Check during reset: SCLK is still high, so SCLK_RISE pulses afterwards
        assert int(dut.uo_out.value) == 0, "uo_out not low during reset"
        assert int(dut.uio_out.value) == 0, "LAST_BYTE not cleared by reset"
        dut.rst_n.value = 1
        bus.received.clear()
        await bus.send([0x3C, 0x81])
        assert bus.received == [0x3C, 0x81], (
            f"reset after {bits_before_reset} bits: got {bytes(bus.received).hex(' ')}"
        )


@cocotb.test()
async def test_29_reset_mid_settings_load(dut):
    """C2, C4: a load interrupted by reset doesn't count, even if it carries on."""
    bus = Bus(dut)
    await bus.start()
    for wait in (400, 1000, 4000, 7000, 8000):
        loading = cocotb.start_soon(bus.load([0x9F]))
        await Timer(wait, unit="ns")
        assert not loading.done(), "the load finished before the reset"
        await bus.reset()
        await loading  # the rest of the 80 bits still arrive
        await bus.press_arm()
        assert bus.armed == 0, f"armed after a reset {wait} ns into a load"
        await bus.load([0x9F])
        await bus.press_arm()
        assert bus.armed == 1, "a full load should work after the reset"


@cocotb.test()
async def test_30_reset_during_trig_pulse(dut):
    """C4: reset cuts a TRIG pulse short."""
    bus = Bus(dut)
    await bus.start()
    await bus.load([0x9F], repeat=1)
    await bus.press_arm()
    sending = cocotb.start_soon(bus.send([0x9F]))
    for _ in range(200):
        await FallingEdge(dut.clk)
        if int(dut.uo_out.value) & 1:
            break
    else:
        assert False, "TRIG never went high"
    # TRIG normally lasts 5 clocks, so check after 1, not after it has ended
    dut.rst_n.value = 0
    await FallingEdge(dut.clk)
    assert int(dut.uo_out.value) == 0, "reset did not end the TRIG pulse"
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await sending
    assert int(dut.uo_out.value) & 0b11 == 0, "TRIG or ARMED came back after reset"


@cocotb.test()
async def test_31_learn_during_settings_load(dut):
    """LEARN remains functional while the settings port is loading."""
    bus = Bus(dut)
    await bus.start()
    await bus.set_learn(1)
    loading = cocotb.start_soon(
        bus.load([0x00], repeat=1, mode=UNSEEN_MODE)
    )
    # This command is deliberately received while the settings transaction
    # is still in progress on the independent settings SPI port.
    await bus.send([0x03])
    await loading
    await bus.set_learn(0)
    await bus.press_arm()
    assert await bus.count_fires([0x03]) == 0, (
        "command sent during settings load was not learned"
    )
    assert await bus.count_fires([0xC7]) == 1, (
        "unseen command failed after simultaneous LEARN and settings load"
    )


@cocotb.test()
async def test_32_uneven_spi_clocks_both_ports(dut):
    """S2: both ports work at 10 MHz when the clock is 30/70 or 70/30."""
    bus = Bus(dut)
    await bus.start()
    old = [0] * 80
    for low, high in ((30, 70), (70, 30)) * 10:
        # The next load reads this one back, which proves that it went in
        pattern = [random.randrange(256), random.randrange(256)]
        new = settings_bits(pattern, repeat=1)
        got = await bus.load_bits(new, low_ns=low, high_ns=high)
        assert got == old, f"settings readback failed at {low}/{high} ns"
        old = new
        await bus.press_arm()
        bus.received.clear()
        bus.fires.clear()
        await bus.send(pattern, low_ns=low, high_ns=high)
        assert bus.received == pattern, f"watched port failed at {low}/{high} ns"
        assert len(bus.fires) == 1, f"no trigger at {low}/{high} ns"


@cocotb.test()
async def test_33_arm_minimum_high_time(dut):
    """A1: a 40 ns ARM pulse always arms, whenever it lands."""
    bus = Bus(dut)
    await bus.start()
    await bus.load([0x9F])
    for _ in range(200):
        await bus.set_learn(1)  # disarm
        await bus.set_learn(0)
        assert bus.armed == 0
        await Timer(random.randint(1, 40), unit="ns")  # vary the clock alignment
        bus.arm = 1
        bus.pins(*bus.levels)
        await Timer(40, unit="ns")
        bus.arm = 0
        bus.pins(*bus.levels)
        await Timer(100, unit="ns")
        assert bus.armed == 1, "missed a 40 ns ARM pulse"


@cocotb.test()
async def test_34_minimum_gap_between_settings_loads(dut):
    """C2: two loads exactly 40 ns apart both work, whenever they land."""
    bus = Bus(dut)
    await bus.start()
    for _ in range(50):
        first, second = random.sample(range(256), 2)
        await bus.load([first], repeat=1, post_cs_ns=20)
        await bus.load([second], repeat=1, pre_cs_ns=20)  # 20 + 20 = 40 ns gap
        await bus.press_arm()
        assert bus.armed == 1, "a load 40 ns after another was not accepted"
        assert await bus.count_fires([first]) == 0, "still using the first load"
        assert await bus.count_fires([second]) == 1, "not using the second load"

@cocotb.test()
async def test_35_full_memory(dut):
    """L1: all 256 commands can be remembered at the same time."""
    bus = Bus(dut)
    await bus.start()
    await bus.teach(random.sample(range(256), 256))
    await bus.load([0x00], repeat=1, mode=UNSEEN_MODE)
    await bus.press_arm()
    for command in range(256):
        assert await bus.count_fires([command]) == 0, f"forgot {command:#04x}"
    # Clear it, so that "never fires" can't just mean a dead chip
    await bus.load([0x00], repeat=1, mode=UNSEEN_MODE, clear=1)
    await bus.press_arm()
    for command in range(256):
        assert await bus.count_fires([command]) == 1, f"still knew {command:#04x}"


@cocotb.test()
async def test_36_n_256_repeat(dut):
    """A3, A4: N=256 in repeat mode starts counting again after it fires."""
    bus = Bus(dut)
    await bus.start()
    await bus.load([0xA5], n=0, repeat=1)
    await bus.press_arm()
    for i in range(1, 513):
        await bus.send([0xA5])
        assert len(bus.fires) == i // 256, f"{len(bus.fires)} pulses after {i} matches"
    assert bus.armed == 1, "repeat mode should stay armed"
