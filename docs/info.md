<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

The chip monitors SPI communication, either looking for a specific byte pattern or detecting commands it has never seen before. You configure its detection settings, optionally teach it known commands, arm it, and it produces a trigger when the required number of matching messages has been detected.
## How to test

Test through test.py
## External hardware

None yet