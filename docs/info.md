<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

The chip monitors SPI communication, either looking for a specific byte pattern or detecting commands it has never seen before. You configure its detection settings, optionally teach it known commands, arm it, and it produces a trigger when the required number of matching messages has been detected.
## How to test

### **1. Test settings loading**

- Send an 80-bit configuration through the settings interface.
- Check that the settings are loaded correctly.
- Try loading an incorrect number of bits and verify that the chip does not incorrectly report a successful load.
- Test the `clear_mem` setting to make sure the learning memory is cleared when requested.

### **2. Test pattern matching**

- Configure a specific byte pattern.
- Send an SPI message containing the correct pattern and check that it registers a match.
- Send a message containing an incorrect pattern and check that it does not register a match.
- Test wildcard bits by changing bits that should be ignored and verifying that the message still matches.

### **3. Test unseen command detection**

- Enable learning mode and send several different commands.
- Disable learning mode and send those same commands again. They should not count as unseen.
- Send a new command that was not previously learned and check that it generates a hit.
- Test clearing the memory and verify that previously learned commands can be detected as unseen again.

### **4. Test arming and triggering**

- Load valid settings and arm the chip using the ARM input.
- Send messages that meet the selected detection conditions.
- Check that the trigger activates only after the configured number of hits (`n_matches`) has been reached.
- Verify that messages received before arming do not count.

### **5. Test repeat mode**

- Disable repeat mode and verify that the chip disarms after triggering.
- Enable repeat mode and verify that the chip stays armed and can trigger again after receiving the required number of hits.

### **6. Test different operating modes**

Test all four mode settings:

| Mode | Expected behaviour |
| ---- | -------------------------------------- |
| 0    | Triggers based on pattern matches only |
| 1    | Triggers based on unseen commands only |
| 2    | Triggers based on either condition     |
| 3    | Triggers based on either condition     |

### **7. Test trigger output**

Monitor the output pins and check that:

- `uo_out[0]` produces a trigger pulse when the required number of hits is reached.
- `uo_out[1]` correctly indicates whether the chip is armed.
- `uo_out[2]` indicates whether a hit has been seen since arming.
- `uo_out[3]` indicates whether learning mode is active.

## External hardware

None yet