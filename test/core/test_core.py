import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer


class Core:
    def __init__(self, dut):
        self.dut = dut
        self.matches = 0
        self.fires = 0

    async def start(self, pattern=(0x9F,), wild=(0, 0, 0, 0), n=1, repeat=0):
        d = self.dut
        cocotb.start_soon(Clock(d.clk, 20, unit="ns").start())
        d.sclk.value, d.data.value, d.cs_n.value = 0, 0, 1
        d.arm.value, d.block.value = 0, 0
        self.settings(pattern, wild, n, repeat)
        d.rst_n.value = 0
        await ClockCycles(d.clk, 5)
        await FallingEdge(d.clk)
        d.rst_n.value = 1
        cocotb.start_soon(self.watch())
        await ClockCycles(d.clk, 5)

    def settings(self, pattern, wild=(0, 0, 0, 0), n=1, repeat=0):
        d = self.dut
        # Fill unused pattern bytes with junk: they must not matter
        full = list(pattern) + [random.randrange(256) for _ in range(4 - len(pattern))]
        d.pattern.value = int.from_bytes(bytes(full), "big")
        d.wild.value = int.from_bytes(bytes(wild), "big")
        d.last_byte.value = len(pattern) - 1
        d.n_matches.value = n
        d.repeat_mode.value = repeat

    async def watch(self):
        before = 0
        while True:
            await FallingEdge(self.dut.clk)
            self.matches += int(self.dut.match.value)
            trig = int(self.dut.trig.value)
            self.fires += trig and not before
            before = trig

    async def send(self, message, extra_bits=0):
        d = self.dut
        bits = [(b >> i) & 1 for b in message for i in range(7, -1, -1)]
        bits += [1] * extra_bits
        await Timer(random.randint(1, 40), unit="ns")
        d.cs_n.value = 0
        await Timer(100, unit="ns")
        for bit in bits:
            d.sclk.value, d.data.value = 0, bit
            await Timer(50, unit="ns")
            d.sclk.value = 1
            await Timer(50, unit="ns")
        d.sclk.value = 0
        await Timer(50, unit="ns")
        d.cs_n.value = 1
        await Timer(200, unit="ns")

    async def press_arm(self):
        self.dut.arm.value = 1
        await Timer(100, unit="ns")
        self.dut.arm.value = 0
        await Timer(100, unit="ns")


# ---- Matcher ----


@cocotb.test()
async def test_m1_one_byte(dut):
    """P1: a 1-byte pattern matches its byte and nothing else."""
    c = Core(dut)
    await c.start(pattern=[0x9F])
    for value in range(256):
        before = c.matches
        await c.send([value])
        assert c.matches - before == (value == 0x9F), f"wrong result for {value:#04x}"


@cocotb.test()
async def test_m2_wildcards(dut):
    """P1: ignored bits don't matter, all others do."""
    c = Core(dut)
    await c.start(pattern=[0xA5], wild=[0x0F, 0, 0, 0])
    for value in range(256):
        before = c.matches
        await c.send([value])
        assert c.matches - before == (value >> 4 == 0xA), f"wrong result for {value:#04x}"


@cocotb.test()
async def test_m3_position(dut):
    """P1: the pattern must be at the start of the message."""
    c = Core(dut)
    await c.start(pattern=[0x03, 0x00])
    await c.send([0xFF, 0x03, 0x00])
    assert c.matches == 0, "matched in the middle of a message"
    await c.send([0x03])
    await c.send([0x00])
    assert c.matches == 0, "joined two messages together"
    await c.send([0x03], extra_bits=5)
    assert c.matches == 0, "matched an unfinished byte"
    await c.send([0x03, 0x00])
    assert c.matches == 1, "missed a real match"


@cocotb.test()
async def test_m4_once_per_message(dut):
    """A3, P2: later bytes are ignored."""
    c = Core(dut)
    await c.start(pattern=[0x77])
    await c.send([0x77] * 6)
    assert c.matches == 1, f"expected 1 match, got {c.matches}"


@cocotb.test()
async def test_m5_random(dut):
    """1,000 messages, most of them a match or one bit away from it."""
    c = Core(dut)
    await c.start()
    hits = 0
    for _ in range(1000):
        length = random.randint(1, 4)
        pattern = [random.randrange(256) for _ in range(length)]
        wild = [random.choice([0, 0, 0xFF, random.randrange(256)]) for _ in range(4)]
        c.settings(pattern, wild)
        message = [p ^ (random.randrange(256) & w) for p, w in zip(pattern, wild)]
        if random.random() < 0.5:
            message[random.randrange(length)] ^= 1 << random.randrange(8)
        message += [random.randrange(256) for _ in range(random.randint(0, 2))]
        message = message[: random.choice([len(message)] * 4 + [length - 1 or 1])]
        want = len(message) >= length and all(
            (m ^ p) & ~w & 0xFF == 0 for m, p, w in zip(message, pattern, wild)
        )
        before = c.matches
        await c.send(message)
        assert c.matches - before == want, (
            f"pattern {bytes(pattern).hex(' ')} wild {bytes(wild[:length]).hex(' ')} "
            f"message {bytes(message).hex(' ')}: expected match={want}"
        )
        hits += want
    assert 200 < hits < 800  # check that the test itself is balanced


# ---- Trigger ----


@cocotb.test()
async def test_t1_one_shot(dut):
    """A4: one-shot fires once, then disarms."""
    c = Core(dut)
    await c.start()
    await c.send([0x9F])
    assert c.fires == 0, "fired without being armed"
    await c.press_arm()
    assert dut.armed.value == 1
    await c.send([0x9F])
    assert c.fires == 1 and dut.armed.value == 0
    await c.send([0x9F])
    assert c.fires == 1, "fired again after disarming"
    await c.press_arm()
    await c.send([0x9F])
    assert c.fires == 2, "did not fire after arming again"


@cocotb.test()
async def test_t2_nth_match(dut):
    """A3, A4: fires on every Nth match in repeat mode."""
    for n in (1, 2, 5, 255):
        c = Core(dut)
        await c.start(n=n, repeat=1)
        await c.press_arm()
        for i in range(1, 2 * n + 1):
            await c.send([0x9F])
            assert c.fires == i // n, f"N={n}: {c.fires} pulses after {i} matches"
        assert dut.armed.value == 1, "repeat mode should stay armed"


@cocotb.test()
async def test_t3_seen(dut):
    """A5: SEEN goes high on the first match and clears on the next arm."""
    c = Core(dut)
    await c.start(n=3)
    await c.press_arm()
    assert dut.seen.value == 0
    await c.send([0x9F])
    assert dut.seen.value == 1 and c.fires == 0
    await c.press_arm()
    assert dut.seen.value == 0, "arming should clear SEEN"
    await c.send([0x9F])
    await c.send([0x9F])
    assert c.fires == 0, "arming should restart the count"
    await c.send([0x9F])
    assert c.fires == 1


@cocotb.test()
async def test_t4_block(dut):
    """A1, A6: blocking disarms, and ARM must rise again afterwards."""
    c = Core(dut)
    await c.start()
    await c.press_arm()
    dut.block.value = 1
    await Timer(100, unit="ns")
    assert dut.armed.value == 0, "block should disarm"
    dut.arm.value = 1  # ARM rises while blocked, and stays high
    for _ in range(8):  # not even for one clock
        await FallingEdge(dut.clk)
        assert dut.armed.value == 0, "ARM should be ignored while blocked"
    dut.block.value = 0
    await Timer(100, unit="ns")
    assert dut.armed.value == 0, "should stay disarmed until ARM rises again"
    await c.send([0x9F])
    assert c.fires == 0
    dut.arm.value = 0
    await Timer(100, unit="ns")
    await c.press_arm()
    await c.send([0x9F])
    assert c.fires == 1


@cocotb.test()
async def test_t5_arm_mid_message(dut):
    """A2: arming mid-message waits for the next message."""
    c = Core(dut)
    await c.start(pattern=[0x01, 0x02])
    sending = cocotb.start_soon(c.send([0x01, 0x02]))
    await Timer(900, unit="ns")
    await c.press_arm()
    await sending
    assert c.fires == 0 and dut.seen.value == 0, "counted a partly seen message"
    await c.send([0x01, 0x02])
    assert c.fires == 1, "missed the next message"
