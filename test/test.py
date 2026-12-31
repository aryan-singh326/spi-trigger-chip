import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer

HALF_BIT = 50  # ns, so SCLK runs at 10 MHz


class Bus:
    """Drives the watched SPI pins and records what the chip reports."""

    def __init__(self, dut):
        self.dut = dut
        self.received = []
        self.rises = 0

    def pins(self, sclk, data, cs_n):
        self.dut.ui_in.value = sclk | (data << 1) | (cs_n << 2)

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
        await ClockCycles(self.dut.clk, 5)

    async def watch(self):
        while True:
            await FallingEdge(self.dut.clk)
            out = int(self.dut.uo_out.value)
            if out & 0x40:
                self.rises += 1
            if out & 0x80:
                self.received.append(int(self.dut.uio_out.value))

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
