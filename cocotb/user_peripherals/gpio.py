# SPDX-License-Identifier: Apache-2.0

import cocotb

from tqv import TinyQV

GPIO_OUT = 0x00
GPIO_OE = 0x08
GPIO_PULL_UP = 0x0C
GPIO_PULL_DOWN = 0x10


@cocotb.test()
async def test_gpio(dut):
    """Exercise GPIO at the pads and check that subword writes preserve other lanes."""
    tqv = TinyQV(dut, 1)
    # Select GPIO on pin 0 and release all external drivers to observe the chip's pulls.
    await tqv.reset(gpio_outputs=1)
    dut.gpio_in.value = "Z" * len(dut.gpio_in)

    pins = (0, 8, 16, 24)
    pin_mask = 0x01010101
    await tqv.write_word_reg(GPIO_OE, pin_mask)

    # OUT is cleared before testing OE. OE is cleared before testing the pulls.
    for reg, name, pin_set, pin_clear in (
        (GPIO_OUT, "OUT", "1", "0"),
        (GPIO_OE, "OE", "0", "Z"),
        (GPIO_PULL_UP, "PULL_UP", "1", "Z"),
        (GPIO_PULL_DOWN, "PULL_DOWN", "0", "Z"),
    ):
        async def check(expected, operation):
            pad_values = dut.gpio_out.value
            for pin in pins:
                level = pin_set if expected & (1 << pin) else pin_clear
                assert str(pad_values[pin]) == level, (
                    f"{name} after {operation}: GPIO {pin} is {pad_values[pin]}, expected {level}"
                )
            actual = await tqv.read_word_reg(reg)
            assert actual == expected, (
                f"{name} after {operation}: read {actual:#010x}, expected {expected:#010x}"
            )

        await tqv.write_word_reg(reg, pin_mask)
        await check(pin_mask, "word write")

        # Set bits above the store width in the source register to check they are ignored.
        await tqv.write_byte_reg(reg, 0x400)
        await check(0x01010100, "low byte write")
        await tqv.write_hword_reg(reg, 0x00020001)
        await check(0x01010001, "low halfword write")

        await tqv.write_byte_reg(reg + 1, 1)
        await check(pin_mask, "second byte write")
        assert await tqv.read_byte_reg(reg + 1) == 1
        await tqv.write_hword_reg(reg + 2, 0x100)
        await check(0x01000101, "upper halfword write")
        assert await tqv.read_hword_reg(reg + 2) == 0x100
        await tqv.write_byte_reg(reg + 2, 1)
        await check(pin_mask, "third byte write")
        await tqv.write_byte_reg(reg + 3, 0x80)
        await check(0x80010101, "fourth byte write")

        await tqv.write_word_reg(reg, 0)
        await check(0, "word clear")
