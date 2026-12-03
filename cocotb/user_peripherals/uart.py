# SPDX-FileCopyrightText: © 2024 Tiny Tapeout
# SPDX-License-Identifier: Apache-2.0

import random

import cocotb
from cocotb.triggers import ClockCycles, Timer

from tqv import TinyQV

PERIPHERAL_NUM = 2
FREQ = 48000000
ALTERNATE_RX_GPIO = 2


async def expect_byte(dut, uart_byte, tx_gpio=None, bit_time=8680):
    def read_tx():
        if tx_gpio is None:
            return dut.uart_tx.value
        return dut.gpio_out.value[tx_gpio]

    await Timer(bit_time // 2, "ns")
    assert read_tx() == 0
    for i in range(8):
        await Timer(bit_time, "ns")
        assert read_tx() == (uart_byte & 1)
        uart_byte >>= 1
    await Timer(bit_time, "ns")
    assert read_tx() == 1
    await Timer(bit_time // 2, "ns")
    assert read_tx() == 1


# check_rts = 0, no checking
# check_rts = 1, check stays low
# check_rts = 2, check goes high after start bit
async def send_byte(dut, val, check_rts=1, rx_gpio=None, rts_gpio=None, bit_time=8680):
    def drive_rx(value):
        if rx_gpio is None:
            dut.uart_rx.value = value
        else:
            gpio = dut.gpio_in.value
            gpio[rx_gpio] = value
            dut.gpio_in.value = gpio

    def read_rts():
        if rts_gpio is None:
            return dut.uart_rts.value
        return dut.gpio_out.value[rts_gpio]

    if check_rts != 0:
        assert read_rts() == 0

    drive_rx(0)
    await Timer(bit_time, "ns")
    for i in range(8):
        drive_rx(val & 1)
        await Timer(bit_time, "ns")
        if check_rts != 0:
            assert read_rts() == check_rts - 1
        val >>= 1
    drive_rx(1)
    await Timer(bit_time, "ns")
    if check_rts != 0:
        assert read_rts() == check_rts - 1


@cocotb.test()
async def test_basic(dut):
    dut._log.info("Start")

    tqv = TinyQV(dut, PERIPHERAL_NUM)

    # Reset
    await tqv.reset()

    dut._log.info("UART basic TX and RX")

    # Test sending several bytes
    for i in range(5):
        val = random.randint(0, 255)
        await tqv.write_byte_reg(0, val)
        await expect_byte(dut, val)

    # Test receiving several bytes
    for i in range(5):
        val = random.randint(0, 255)
        await send_byte(dut, val)
        assert await tqv.read_byte_reg(0) == val

    # Test RTS goes high if a second byte arrives before the first is read.
    val = random.randint(0, 255)
    val2 = random.randint(0, 255)
    await send_byte(dut, val)
    await send_byte(dut, val2, check_rts=2)
    assert await tqv.read_byte_reg(0) == val
    assert await tqv.read_byte_reg(0) == val2

    val = random.randint(0, 255)
    val2 = random.randint(0, 255)
    val3 = random.randint(0, 255)
    await send_byte(dut, val)
    await send_byte(dut, val2, check_rts=2)
    assert await tqv.read_byte_reg(0) == val
    await send_byte(dut, val3, check_rts=2)
    assert await tqv.read_byte_reg(0) == val2
    assert await tqv.read_byte_reg(0) == val3

    # Check TX is sent on every even pin
    for i in range(0, 8, 2):
        val = random.randint(0, 255)
        await tqv.write_byte_reg(0, val)
        await expect_byte(dut, val, tx_gpio=i)

    # Check RTS is sent on every odd pin
    for i in range(1, 8, 2):
        val = random.randint(0, 255)
        val2 = random.randint(0, 255)
        await send_byte(dut, val, rts_gpio=i)
        await send_byte(dut, val2, check_rts=2, rts_gpio=i)
        assert await tqv.read_byte_reg(0) == val
        assert await tqv.read_byte_reg(0) == val2

    # Reconfigure GPIO 2 from TX to an idle-high input before selecting it for RX.
    rx_mask = 1 << ALTERNATE_RX_GPIO
    gpio_outputs = ((1 << len(dut.gpio_in)) - 1) & ~rx_mask
    await tqv.reset(initial_ui_in=rx_mask, gpio_outputs=gpio_outputs)
    assert await tqv.read_byte_reg(0xc) == 2
    await tqv.write_byte_reg(0xc, 1)
    assert await tqv.read_byte_reg(0xc) == 1
    val = random.randint(0, 255)
    val2 = random.randint(0, 255)
    await send_byte(dut, val, rx_gpio=ALTERNATE_RX_GPIO)
    await send_byte(dut, val2, check_rts=2, rx_gpio=ALTERNATE_RX_GPIO)
    assert await tqv.read_byte_reg(0) == val
    assert await tqv.read_byte_reg(0) == val2

@cocotb.test()
async def test_divider(dut):
    dut._log.info("Start")

    tqv = TinyQV(dut, PERIPHERAL_NUM)

    # Reset
    await tqv.reset()

    for baud in (1000000, 57600):
        divider = FREQ // baud
        bit_time = 1000000000 // baud
        dut._log.info(f"Test {baud} baud, divider {divider}")

        # Set up divider
        await tqv.write_word_reg(0x8, divider)
        assert await tqv.read_word_reg(0x8) == divider

        # Test UART TX
        val = 0x54
        await tqv.write_byte_reg(0, val, sync=False)
        await expect_byte(dut, val, bit_time=bit_time)

        # Test UART RX
        for j in range(3):
            val = random.randint(0, 255)
            val2 = random.randint(0, 255)
            await send_byte(dut, val, bit_time=bit_time)
            await send_byte(dut, val2, check_rts=2, bit_time=bit_time)
            assert await tqv.read_byte_reg(0) == val
            assert await tqv.read_byte_reg(0) == val2


@cocotb.test()
async def test_start_glitch(dut):
    tqv = TinyQV(dut, PERIPHERAL_NUM)
    await tqv.reset()

    divider = 15
    clocks_per_bit = divider + 1
    await tqv.write_word_reg(0x8, divider)

    # Pulse RX low for one sampled clock, then wait a full frame for a false byte.
    await ClockCycles(dut.clk_PAD, 1, rising=False)
    dut.uart_rx.value = 0
    await ClockCycles(dut.clk_PAD, 1, rising=False)
    dut.uart_rx.value = 1
    await ClockCycles(dut.clk_PAD, 10 * clocks_per_bit)
    assert (await tqv.read_byte_reg(0x4)) & 0x2 == 0, "Start glitch set RX ready"

    bit_time = 1_000_000_000 * clocks_per_bit // FREQ
    await send_byte(dut, 0xA5, bit_time=bit_time)
    assert (await tqv.read_byte_reg(0x4)) & 0x2 == 0x2
    assert await tqv.read_byte_reg(0) == 0xA5
