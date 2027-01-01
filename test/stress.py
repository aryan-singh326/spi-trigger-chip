"""Random stress test: 100,000 messages, checked against a model of the spec.

Run it all:        make COCOTB_TEST_MODULES=stress FST=-none
Replay one block:  STRESS_SEED=... STRESS_BLOCK=... make COCOTB_TEST_MODULES=stress

The run is split into blocks of 1,000 messages. Each block starts with a reset
and its own seed, so a failure can be replayed on its own, with a waveform.
"""

import os
import random
from collections import Counter

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, Timer
from cocotb.utils import get_sim_time

from test import Bus, settings_bits

SEED = int(os.environ.get("STRESS_SEED") or random.SystemRandom().randrange(10**6))
ONE_BLOCK = os.environ.get("STRESS_BLOCK")
BLOCKS = int(os.environ.get("STRESS_BLOCKS") or 100)
PER_BLOCK = 1000


def clock_shape():
    """Random low and high times. S2: never faster than 10 MHz."""
    period = random.choice([100, 100, random.randint(100, 300)])
    low = random.randint(30, period - 30)
    return low, period - low


class Model:
    """What the spec says the chip should do. Knows nothing about the Verilog."""

    def __init__(self):
        self.known = set()  # learned commands
        self.settings = None  # None = no good load yet
        self.old_bits = [0] * 80  # what SET_OUT should show next
        self.armed = self.seen = self.learning = False
        self.count = 0
        self.last_byte = 0

    def load(self, bits, settings):
        self.armed = False  # A6
        if len(bits) == 80:  # C2
            self.settings, self.old_bits = settings, bits
            if settings["clear"]:
                self.known.clear()  # L3
        else:
            self.settings, self.old_bits = None, None

    def arm(self):
        if self.settings and not self.learning:  # A1, C2
            self.armed, self.seen, self.count = True, False, 0  # A5

    def find_hit(self, data):
        """Which byte of this message causes a match? None if there isn't one."""
        s = self.settings
        if not s or not data:
            return None
        hits = []
        size = len(s["pattern"])
        if s["mode"] != 1 and len(data) >= size:  # P1, P2
            if all((d ^ p) & ~w & 0xFF == 0
                   for d, p, w in zip(data, s["pattern"], s["wild"])):
                hits.append(size - 1)
        if s["mode"] != 0 and data[0] not in self.known:  # L2
            hits.append(0)
        return min(hits) if hits else None  # A3: once per message

    def message(self, data, ignored):
        """Returns the byte that should fire TRIG, or None."""
        if data:
            self.last_byte = data[-1]  # M4
        if ignored:  # A2: armed or started learning partway through
            return None
        if self.learning and data:
            self.known.add(data[0])  # L1
        hit = self.find_hit(data)
        if not self.armed or hit is None:
            return None
        self.seen = True
        self.count += 1
        if self.count < (self.settings["n"] or 256):
            return None
        self.count = 0
        self.armed = bool(self.settings["repeat"])  # A4
        return hit


class Stress(Bus):
    def __init__(self, dut, cover):
        super().__init__(dut)
        self.model = Model()
        self.cover = cover
        self.idle = 0

    async def set_pin(self, name, level):
        setattr(self, name, level)
        self.pins(*self.levels)

    async def arm_pulse(self):
        await self.set_pin("arm", 1)
        await Timer(random.choice([40, random.randint(40, 200)]), unit="ns")
        await self.set_pin("arm", 0)
        await Timer(100, unit="ns")

    async def random_load(self):
        s = {
            "pattern": [random.choice(self.pool) for _ in range(random.randint(1, 4))],
            "wild": [random.choice([0, 0, 0xFF, random.randrange(256)]) for _ in range(4)],
            "n": random.choice([1, 1, 2, 3, random.randint(4, 9)]),
            "repeat": random.randint(0, 1),
            "mode": random.randint(0, 3),
            "clear": int(random.random() < 0.15),
        }
        bits = settings_bits(**s)
        if random.random() < 0.1:
            bits = (bits * 3)[: random.choice([1, 40, 79, 81, 160, 208])]
        low, high = clock_shape()
        want = self.model.old_bits
        got = await self.load_bits(bits, low, high, random.randint(1, 40), 60)
        if want and len(bits) == 80:
            assert got == want, "C3: SET_OUT did not show the old settings"
        self.model.load(bits, s)
        self.cover["load length", "80" if len(bits) == 80 else "wrong"] += 1
        if len(bits) == 80:
            for key in ("mode", "repeat", "clear"):
                self.cover[key, s[key]] += 1
            self.cover["N", min(s["n"], 4)] += 1
            self.cover["pattern length", len(s["pattern"])] += 1

    def pick_message(self):
        """Aim for interesting messages: matches, near misses and new commands."""
        data = [random.choice(self.pool) for _ in range(random.randint(1, 5))]
        s = self.model.settings
        if s and random.random() < 0.5:
            match = [p ^ (random.randrange(256) & w) for p, w in zip(s["pattern"], s["wild"])]
            if random.random() < 0.3:
                match[random.randrange(len(match))] ^= 1 << random.randrange(8)
            data = match + data[: random.randint(0, 1)]
        if random.random() < 0.1:
            data[0] = random.randrange(256)
        if random.random() < 0.05:
            data = data[: random.randint(0, len(data) - 1)]
        return data

    async def send_one(self, data, cs_n=0, event=None, gap=100):
        """One message with random timing. event runs partway through it."""
        extra = random.randint(1, 7) if random.random() < 0.15 else 0
        bits = [(b >> i) & 1 for b in data for i in range(7, -1, -1)]
        bits += [random.randint(0, 1) for _ in range(extra)]
        low, high = clock_shape()
        idle = self.idle
        if random.random() < 0.2:
            idle = self.idle = 1 - self.idle
            self.pins(idle, 0, 1)
            await Timer(60, unit="ns")
        self.byte_edges = []
        self.pins(idle, random.randint(0, 1), cs_n)
        await Timer(random.randint(60, 150), unit="ns")
        event_at = random.randrange(len(bits)) if event and bits else None
        for i, bit in enumerate(bits):
            self.pins(0, bit, cs_n)
            await Timer(low, unit="ns")
            if i == event_at:
                await event()  # SCLK simply pauses, which SPI allows
            self.pins(1, bit, cs_n)
            if i % 8 == 7:
                self.byte_edges.append(get_sim_time("ns"))
            await Timer(high, unit="ns")
        self.pins(idle, 0, cs_n)
        await Timer(random.randint(60, 150), unit="ns")
        self.pins(idle, random.randint(0, 1), 1)
        await Timer(gap, unit="ns")
        if cs_n == 0:
            self.cover["SPI mode", 3 if idle else 0] += 1
            self.cover["unfinished byte", bool(extra)] += 1
            self.cover["speed", "10 MHz" if low + high == 100 else "slower"] += 1
            self.cover["message bytes", len(data)] += 1
            if data:
                self.cover["command", data[0]] += 1

    async def message(self):
        m = self.model
        data = self.pick_message()
        event, ignored = None, False
        # If this message could fire, the answer would depend on whether that
        # happens before or after the event, so only use one that can't
        can_fire = m.armed and m.find_hit(data) is not None
        if random.random() < 0.05 and data and not m.learning and not can_fire:
            if random.random() < 0.6:
                event, ignored = self.arm_pulse, True
                m.arm()
                self.cover["mid-message", "ARM"] += 1
            else:

                async def event():
                    await self.set_pin("learn", 1)
                    await Timer(60, unit="ns")

                ignored = True
                m.learning, m.armed = True, False
                self.cover["mid-message", "LEARN"] += 1
        want = m.message(data, ignored)
        # Half the time, the next message follows right away, before any checks
        self.in_burst = random.random() < 0.5
        gap = random.choice([40, random.randint(40, 300)]) if self.in_burst else 100
        await self.send_one(data, event=event, gap=gap)
        if want is not None:
            self.expected.append(self.byte_edges[want])
        if self.in_burst:
            self.cover["gap", "40 ns" if gap == 40 else "longer"] += 1
        else:
            self.cover["gap", "longer"] += 1
            await self.check()

    async def check(self):
        """Compare everything since the last check with the model."""
        m = self.model
        await Timer(140, unit="ns")  # let a TRIG pulse finish
        assert len(self.fires) == len(self.expected), (
            f"expected {len(self.expected)} TRIG pulses, got {len(self.fires)}"
        )
        for edge, (start, length) in zip(self.expected, self.fires):
            assert 0 < start - edge <= 120 and length == 100, (
                f"S3: TRIG after {start - edge} ns, for {length} ns"
            )
            self.cover["TRIG", "fired"] += 1
        self.expected.clear()
        self.fires.clear()
        out = int(self.dut.uo_out.value)
        got = (out >> 1 & 1, out >> 2 & 1, out >> 3 & 1, int(self.dut.uio_out.value))
        expect = (int(m.armed), int(m.seen), int(m.learning), m.last_byte)
        assert got == expect, f"(ARMED, SEEN, LEARNING, LAST_BYTE) = {got}, expected {expect}"

    async def between(self):
        """Sometimes do something between two messages."""
        m, roll = self.model, random.random()
        if roll < 0.10:
            if random.random() < 0.3:  # traffic carries on during the load
                m.armed = False
                loading = cocotb.start_soon(self.random_load())
                await Timer(200, unit="ns")
                while not loading.done():
                    data = [random.choice(self.pool)]
                    if m.learning:
                        break
                    await self.send_one(data)
                    m.last_byte = data[-1]
                    self.sent += 1
                await loading
                self.cover["traffic during load", "yes"] += 1
            else:
                await self.random_load()
            await self.arm_pulse()
            m.arm()
        elif roll < 0.20:
            await self.arm_pulse()
            m.arm()
        elif roll < (0.45 if m.learning else 0.23):
            m.learning = not m.learning
            await self.set_pin("learn", int(m.learning))
            await Timer(100, unit="ns")
            if m.learning:
                m.armed = False  # A6
        elif roll < 0.48:
            await self.send_one([random.randrange(256)], cs_n=1)  # M1: another chip
            self.cover["other chip's traffic", "yes"] += 1
        elif roll < 0.483:
            await self.set_pin("learn", 0)
            await self.reset()
            await Timer(100, unit="ns")
            self.model = Model()
            self.cover["reset", "yes"] += 1
        else:
            return
        await self.check()

    async def block(self, number):
        random.seed(f"{SEED}-{number}")
        # A small pool of bytes, so that repeats and matches are common
        self.pool = random.sample(range(256), 8)
        self.arm = self.learn = 0
        self.set_pins, self.idle = 0b100, 0
        self.pins(0, 0, 1)
        await self.reset()
        await FallingEdge(self.dut.clk)  # always start at the same clock phase
        self.model, self.sent = Model(), 0
        self.fires.clear()
        self.received.clear()
        self.expected, self.in_burst = [], False
        while self.sent < PER_BLOCK or self.in_burst:
            if not self.in_burst:
                await self.between()
            await self.message()
            self.sent += 1


WANTED = {
    "mode": [0, 1, 2, 3], "repeat": [0, 1], "clear": [0, 1], "N": [1, 2, 3, 4],
    "pattern length": [1, 2, 3, 4], "SPI mode": [0, 3], "gap": ["40 ns", "longer"],
    "speed": ["10 MHz", "slower"], "unfinished byte": [False, True],
    "load length": ["80", "wrong"], "mid-message": ["ARM", "LEARN"],
    "message bytes": [0, 1, 2, 3, 4, 5], "traffic during load": ["yes"],
    "other chip's traffic": ["yes"], "reset": ["yes"], "TRIG": ["fired"],
}


@cocotb.test()
async def stress(dut):
    cover = Counter()
    bus = Stress(dut, cover)
    await bus.start()
    blocks = [int(ONE_BLOCK)] if ONE_BLOCK else range(BLOCKS)
    print(f"\nSTRESS_SEED={SEED}, {len(blocks)} block(s) of {PER_BLOCK:,} messages")
    total = 0
    for number in blocks:
        try:
            await bus.block(number)
        except AssertionError as error:
            print(f"\nFAILED in block {number}, message {bus.sent + 1}: {error}")
            print("Replay just this block, with a waveform:")
            print(f"  STRESS_SEED={SEED} STRESS_BLOCK={number} "
                  "make COCOTB_TEST_MODULES=stress\n")
            raise
        total += bus.sent
        if (number + 1) % 10 == 0:
            print(f"  {total:>7,} messages OK")
    print(f"\n{total:,} messages, no missed or false triggers. Coverage:")
    for name, values in WANTED.items():
        print(f"  {name:22}" + "  ".join(f"{v}: {cover[name, v]:,}" for v in values))
    commands = sum(1 for key in cover if key[0] == "command")
    print(f"  {'different commands':22}{commands} of 256\n")
    if not ONE_BLOCK and BLOCKS >= 20:
        missing = [f"{n} {v}" for n, vs in WANTED.items() for v in vs if not cover[n, v]]
        assert not missing and commands == 256, f"never tested: {missing}"
