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

    async def load_bits(self, bits):
        """Send bits to the settings port. Returns the bits that came out."""
        out = []

        async def step(set_clk, set_data, set_cs_n, wait):
            self.set_pins = set_clk | (set_data << 1) | (set_cs_n << 2)
            self.pins(*self.levels)
            await Timer(wait, unit="ns")

        await Timer(random.randint(1, 40), unit="ns")
        await step(0, 0, 0, 100)
        for bit in bits:
            await step(0, bit, 0, HALF_BIT)
            out.append((int(self.dut.uo_out.value) >> 4) & 1)
            await step(1, bit, 0, HALF_BIT)
        await step(0, 0, 0, HALF_BIT)
        await step(0, 0, 1, 200)
        return out

    async def load(self, pattern, wild=(0, 0, 0, 0), n=1, repeat=0, mode=0, clear=0):
        bits = settings_bits(pattern, wild, n, repeat, mode, clear)
        return await self.load_bits(bits)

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

    async def send_bits(self, bits, idle=0, cs_n=0):
        """Send one message. idle=0 is SPI mode 0, idle=1 is mode 3."""
        await Timer(random.randint(1, 40), unit="ns")  # not lined up with clk
        self.pins(idle, 0, 1)  # settle SCLK at its idle level first
        await Timer(100, unit="ns")
        self.pins(idle, 0, cs_n)
        await Timer(100, unit="ns")
        for bit in bits:
            self.pins(0, bit, cs_n)
            await Timer(HALF_BIT, unit="ns")
            self.pins(1, bit, cs_n)
            self.last_edge = get_sim_time("ns")
            await Timer(HALF_BIT, unit="ns")
        self.pins(idle, 0, cs_n)
        await Timer(HALF_BIT, unit="ns")
        self.pins(idle, 0, 1)
        await Timer(200, unit="ns")

    async def send(self, data, idle=0):
        bits = [(byte >> i) & 1 for byte in data for i in range(7, -1, -1)]
        await self.send_bits(bits, idle)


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
