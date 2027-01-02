# Verification

Every rule in the chip spec (version 1.4), what proves it, and what is still not proved.

- **Test N** is in `test/test.py` (36 tests, through the chip's pins). GitHub also runs these on the final gates.
- **Core m/t** is in `test/core/test_core.py` (10 tests on the inner blocks). GitHub does not run these, so run them by hand.
- **Stress** is `test/stress.py`: 100,000 random messages, compared with a Python model of the spec.
- **Timing report** is `stats/metrics.csv` from the layout build.

## Speed

| Rule | Proved by | What is not proved |
|---|---|---|
| S1 | Timing report: worst setup slack +12.75 ns, worst hold slack +0.134 ns. Simulation does not prove this, because simulated gates have no real delay. | Recheck on the final build. |
| S2 | Tests 5, 12 and 32, stress. Both ports at 10 MHz, with clocks from 30/70 to 70/30. | High or low times under 30 ns. |
| S3 | Tests 7 and 23, and `check()` in stress. Delay and length of every TRIG pulse, for both trigger types. | Delay through the chip's pins. Measure it on the real chip. |

## Messages

| Rule | Proved by | What is not proved |
|---|---|---|
| M1 | Tests 4 and 22, stress. Message edges, and traffic meant for other chips. | Noise on CS_N. |
| M2 | Tests 2, 5 and 32, stress. Bit order, in SPI modes 0 and 3. | Modes 1 and 2, which the spec does not support. |
| M3 | Tests 3, 19 and 28, core m3, stress. Unfinished bytes are never matched, learned or shown. | |
| M4 | Tests 2, 3 and 5, stress. | |
| M5 | Test 22 (300 messages) and stress (over 20,000), all with gaps of exactly 40 ns. | Shorter gaps. The user must not do this. |
| M6 | Stress keeps CS_N and SCLK at least 60 ns apart, and the chip works. This is a rule for the user, so the chip cannot break it. | Closer edges. The user must not do this. |

## Pattern

| Rule | Proved by | What is not proved |
|---|---|---|
| P1 | Tests 6 and 13, core m1, m2, m3 and m5, stress. All four lengths, with random wildcards. | Every possible pattern. There are too many. |
| P2 | Core m4 and m5. Tests 6 and 20 do not prove it: with this bug planted they still passed, because `hit.v` also limits each message to one match. | |

## Learning

| Rule | Proved by | What is not proved |
|---|---|---|
| L1 | Tests 15, 19 and 35, stress. Each command has its own memory, and all 256 fit at once. | |
| L2 | Tests 14, 15, 20 and 23, stress. | |
| L3 | Test 18, stress. Kept after a normal load, emptied by a clear setting or reset. | |

## Arming

| Rule | Proved by | What is not proved |
|---|---|---|
| A1 | Tests 11, 16 and 33, core t4, stress. A 40 ns pulse arms the chip at 200 different clock alignments. | Shorter pulses. The chip may accept them, and the spec makes no promise. |
| A2 | Tests 8 and 17, core t5, stress (over 2,000 times, at random points in a message). | |
| A3 | Tests 13, 20, 21, 25, 26 and 36, core t2, stress. N = 255 and 256 tested directly. | N from 10 to 254. Not tested one by one. |
| A4 | Tests 6, 13, 21 and 36, core t1 and t2, stress. | |
| A5 | Test 24, core t3, stress. Stress checks SEEN in every trigger mode. | |
| A6 | Tests 10, 11 and 16, core t4, stress. | |

## Settings and reset

| Rule | Proved by | What is not proved |
|---|---|---|
| C1 | Tests 12, 13 and 20, stress. | The 2 unused bits do nothing, so they are not tested. |
| C2 | Tests 9, 10 and 34, stress. Loads of 1, 40, 50, 79, 81, 160 and 208 bits are refused. | Gaps under 40 ns between loads. The user must not do this. |
| C3 | Test 12, stress. | What SET_OUT shows after a load of the wrong length. The spec makes no promise. |
| C4 | Tests 9, 18, 27, 28, 29 and 30, stress. | Reset with no clock running. Reset is synchronous, so it needs a clock edge. |

## Done when

100,176 random messages, no missed or false triggers. Seed: 2027

Seven bugs were planted, at least one in every design file, and stress caught all seven. Two of them needed more than 12,000 messages.

**Limits**

- The Python model and the tests came from the same reading of the spec, so they can share a mistake. An outside reviewer should check the spec itself.
- Stress ran on the Verilog, not on the final gates.
- Simulation cannot show noise or slow edges on real wires.

**AI use:** AI was used for project and code planning. Tests and docs were written partially by AI. Basic code architecture was implemented by AI, Verilog logic was manually coded. 
