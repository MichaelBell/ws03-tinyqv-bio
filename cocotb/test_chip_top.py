# SPDX-FileCopyrightText: © 2025 Project Template Contributors
# SPDX-License-Identifier: Apache-2.0

import random

import cocotb
from cocotb.triggers import ClockCycles, Timer
from riscvmodel.insn import (
    InstructionADDI,
    InstructionLB,
    InstructionLBU,
    InstructionLH,
    InstructionLHU,
    InstructionLUI,
    InstructionLW,
    InstructionSB,
    InstructionSH,
    InstructionSW,
)
from riscvmodel.regnames import a0, a1, a2, a3, a4, a5, sp, tp, x0, x1

from chip_top_tb import slot
from chip_top_utils import (
    bio_config_read,
    bio_config_write,
    expect_store,
    load_bio_program,
    load_val,
    read_byte,
    read_reg,
    send_instr,
    set_defaults,
    start_nops,
    start_read,
    start_up,
    stop_nops,
)


@cocotb.test(skip=slot == "0p5x0p5")
async def test_flash_programming(dut):
    """Check programming SPI passthrough at the pads with the SoC in reset."""
    await set_defaults(dut)
    dut.rst_n_PAD.value = 0
    dut.clk_PAD.value = 0
    dut.prog_clk_PAD.value = 0
    dut.prog_cs.value = 1
    dut.prog_mosi.value = 1
    dut.qspi_data.value = "ZZZZ"
    await Timer(20, "ns")

    assert dut.prog_miso.value == "Z"
    assert dut.bidir_PAD.value[5:4] == "00"

    dut.prog_n.value = 0
    for pattern in range(16):
        cs = pattern & 1
        mosi = (pattern >> 1) & 1
        sck = (pattern >> 2) & 1
        miso = (pattern >> 3) & 1
        dut.prog_cs.value = cs
        dut.prog_mosi.value = mosi
        dut.prog_clk_PAD.value = sck
        dut.qspi_data.value = f"ZZ{miso}Z"
        await Timer(20, "ns")

        assert dut.bidir_PAD.value[0] == cs
        assert dut.bidir_PAD.value[1] == mosi
        assert dut.bidir_PAD.value[3] == sck
        assert dut.prog_miso.value == miso
        assert dut.bidir_PAD.value[7:4] == "1111"

    dut.prog_n.value = 1
    dut.qspi_data.value = "ZZZZ"
    await Timer(20, "ns")
    assert dut.prog_miso.value == "Z"
    assert dut.bidir_PAD.value[5:4] == "00"


@cocotb.test()
async def test_start(dut):
    """Run a simple GPIO test"""

    # Create a logger for this testbench
    logger = cocotb.log

    logger.info("Startup sequence...")

    # Start up
    await start_up(dut)

    logger.info("Running the GPIO test...")

    # Read ID
    await send_instr(dut, InstructionLW(x1, tp, 0x8).encode())
    assert await read_reg(dut, x1) == ord('3') | (ord('0') << 8) | (ord('S') << 16) | (ord('W') << 24)

    # Check BIO ID
    await send_instr(dut, InstructionLUI(a0, 0x9000).encode())
    await send_instr(dut, InstructionLW(x1, a0, 0x4).encode())

    if slot == "0p5x0p5":
        bio_config = 0x04000180
    elif slot == "1x1":
        bio_config = 0x10000480
    else:
        bio_config = 0x08000380
    assert await read_reg(dut, x1) == bio_config

    # Set up GPIO
    await send_instr(dut, InstructionADDI(x1, x0, -1).encode())
    await send_instr(dut, InstructionSW(tp, x1, 0x48).encode())
    await send_instr(dut, InstructionADDI(x1, x0, 1).encode())
    for j in range(6):
        await send_instr(dut, InstructionSB(tp, x1, 0x60 + j).encode())

    dut.uart_rx.value = "Z"

    for i in range(40):
        gpio_out = random.randint(0, (1 << 32) - 1)
        await load_val(dut, x1, gpio_out)
        await send_instr(dut, InstructionSW(tp, x1, 0x40).encode())
        for _ in range(3):
            await send_instr(dut, InstructionADDI(x0, x0, 0).encode())
        for j in range(32):
            assert dut.bidir_PAD.value[j+8] == (1 if (gpio_out >> j) & 1 else 0)

    if slot != "0p5x0p5":
        assert dut.debug_led.value == 0
        await send_instr(dut, InstructionLW(x1, tp, 0x4).encode())
        assert await read_reg(dut, x1) == 0
        await send_instr(dut, InstructionADDI(x1, x0, 1).encode())
        await send_instr(dut, InstructionSW(tp, x1, 0x4).encode())
        await send_instr(dut, InstructionLW(a0, tp, 0x4).encode())
        assert await read_reg(dut, a0) == 1
        assert dut.debug_led.value == 1
        await send_instr(dut, InstructionSW(tp, x0, 0x4).encode())
        for _ in range(3):
            await send_instr(dut, InstructionADDI(x0, x0, 0).encode())        
        assert dut.debug_led.value == 0

    logger.info("Done!")

@cocotb.test()
async def test_uart(dut):
    """Run a simple UART test"""

    # Create a logger for this testbench
    logger = cocotb.log

    logger.info("Startup sequence...")

    # Start up
    await start_up(dut)

    logger.info("Running the UART test...")

    # Use a BIO RAM word whose low address bits match UART TX, it should not queue the byte.
    bio_word = 0x5A
    await load_val(dut, a0, 0x09009000)
    await send_instr(dut, InstructionADDI(x1, x0, bio_word).encode())
    await send_instr(dut, InstructionSW(a0, x1, 0x80).encode())

    # Test UART TX
    uart_byte = 0x54
    await send_instr(dut, InstructionADDI(x1, x0, uart_byte).encode())
    await send_instr(dut, InstructionSW(tp, x1, 0x80).encode())

    await start_nops(dut)
    bit_time = 8680
    await Timer(bit_time / 2, "ns")
    assert dut.uart_tx.value == 0
    for i in range(8):
        await Timer(bit_time, "ns")
        assert dut.uart_tx.value == (uart_byte & 1)
        uart_byte >>= 1
    await Timer(bit_time, "ns")
    assert dut.uart_tx.value == 1

    # Test UART RX
    for j in range(5):
        assert dut.uart_rts.value == 0

        uart_rx_byte = random.randint(0, 255)
        val = uart_rx_byte
        dut.uart_rx.value = 0
        await Timer(bit_time, "ns")
        for i in range(8):
            dut.uart_rx.value = val & 1
            await Timer(bit_time, "ns")
            assert dut.uart_rts.value == 0
            val >>= 1
        dut.uart_rx.value = 1
        await Timer(bit_time, "ns")
        assert dut.uart_rts.value == 0

        uart_rx_byte2 = random.randint(0, 255)
        val = uart_rx_byte2
        dut.uart_rx.value = 0
        await Timer(bit_time, "ns")
        for i in range(8):
            dut.uart_rx.value = val & 1
            await Timer(bit_time, "ns")
            assert dut.uart_rts.value == 1
            val >>= 1
        dut.uart_rx.value = 1
        await Timer(bit_time, "ns")
        assert dut.uart_rts.value == 1

        await stop_nops()

        if j == 0:
            # Both received bytes must remain queued across the BIO read.
            await send_instr(dut, InstructionLW(x1, a0, 0x80).encode())
            assert await read_reg(dut, x1) == bio_word

        await send_instr(dut, InstructionLW(x1, tp, 0x84).encode())
        await read_byte(dut, x1, 0x2)
        await send_instr(dut, InstructionLW(x1, tp, 0x80).encode())
        await read_byte(dut, x1, uart_rx_byte)
        assert dut.uart_rts.value == 0
        await send_instr(dut, InstructionLW(x1, tp, 0x84).encode())
        await read_byte(dut, x1, 0x2)
        await send_instr(dut, InstructionLW(x1, tp, 0x80).encode())
        await read_byte(dut, x1, uart_rx_byte2)
        assert dut.uart_rts.value == 0
        await send_instr(dut, InstructionLW(x1, tp, 0x84).encode())
        await read_byte(dut, x1, 0)

        if j != 4:
            await start_nops(dut)

    logger.info("Done!")

@cocotb.test()
async def test_scratch_memory(dut):

    def encode_sw2(base_reg, reg, imm):
        instr = InstructionSW(base_reg, reg, imm).encode()
        return instr | (3 << 12)

    def encode_sw4(base_reg, reg, imm):
        instr = InstructionSW(base_reg, reg, imm).encode()
        return instr | (7 << 12)

    def encode_lw2(reg, base_reg, imm):
        instr = InstructionLW(reg, base_reg, imm).encode()
        return instr | (3 << 12)

    def encode_lw4(reg, base_reg, imm):
        instr = InstructionLW(reg, base_reg, imm).encode()
        return instr | (7 << 12)

    # Create a logger for this testbench
    logger = cocotb.log

    logger.info("Startup sequence...")

    # Start up
    await start_up(dut)

    if slot == "0p5x0p5":
        RAM_SIZE = 256
        RAM_BASE = 0x300
    elif slot == "0p5x1":
        RAM_SIZE = 512
        RAM_BASE = 0x400
    else:
        RAM_SIZE = 1024 + 512
        RAM_BASE = 0x800
    logger.info(f"Running the Scratch memory test for slot {slot}, {RAM_SIZE} bytes...")

    RAM = [0]*RAM_SIZE
    for i in range(0, RAM_SIZE, 4):
        await send_instr(dut, InstructionADDI(x1, x0, i).encode())
        await send_instr(dut, InstructionSW(x0, x1, i-RAM_BASE).encode())
        RAM[i] = i & 0xff
        RAM[i+1] = i >> 8

    for i in range(0, RAM_SIZE, 4):
        await send_instr(dut, InstructionLW(x1, x0, i-RAM_BASE).encode())
        assert await read_reg(dut, x1) == i

    mask = [0xfff, 0xffe, 0xffc, 0xff8, 0xff0]
    for i in range(20):
        write_len = random.randint(0,4)
        write_addr = random.randint(0,RAM_SIZE - (1 << write_len)) & mask[write_len]
        write_val = random.randint(0,0xffffffff)
        await send_instr(dut, InstructionLUI(a0, (write_val >> 12) + ((write_val >> 11) & 1)).encode())
        await send_instr(dut, InstructionADDI(a0, a0, (write_val & 0xfff) - (0x1000 if write_val & 0x800 else 0)).encode())
        if write_len >= 3:
            write_val2 = random.randint(0,0xffffffff)
            await send_instr(dut, InstructionLUI(a1, (write_val2 >> 12) + ((write_val2 >> 11) & 1)).encode())
            await send_instr(dut, InstructionADDI(a1, a1, (write_val2 & 0xfff) - (0x1000 if write_val2 & 0x800 else 0)).encode())
        if write_len >= 4:
            write_val3 = random.randint(0,0xffffffff)
            write_val4 = random.randint(0,0xffffffff)
            await send_instr(dut, InstructionLUI(a2, (write_val3 >> 12) + ((write_val3 >> 11) & 1)).encode())
            await send_instr(dut, InstructionADDI(a2, a2, (write_val3 & 0xfff) - (0x1000 if write_val3 & 0x800 else 0)).encode())
            await send_instr(dut, InstructionLUI(a3, (write_val4 >> 12) + ((write_val4 >> 11) & 1)).encode())
            await send_instr(dut, InstructionADDI(a3, a3, (write_val4 & 0xfff) - (0x1000 if write_val4 & 0x800 else 0)).encode())

        if write_len == 0: await send_instr(dut, InstructionSB(x0, a0, write_addr-RAM_BASE).encode())
        elif write_len == 1: await send_instr(dut, InstructionSH(x0, a0, write_addr-RAM_BASE).encode())
        elif write_len == 2: await send_instr(dut, InstructionSW(x0, a0, write_addr-RAM_BASE).encode())
        elif write_len == 3: await send_instr(dut, encode_sw2(x0, a0, write_addr-RAM_BASE))
        else: await send_instr(dut, encode_sw4(x0, a0, write_addr-RAM_BASE))

        read_len = write_len
        read_addr = write_addr
        read_val = write_val
        if write_len == 0: read_val &= 0xff
        if write_len == 1: read_val &= 0xffff
        if write_len > 2: read_val2 = write_val2
        if write_len > 3:
            read_val3 = write_val3
            read_val4 = write_val4

        RAM[write_addr] = write_val & 0xff
        if write_len > 0: RAM[write_addr + 1] = (write_val >> 8) & 0xff
        if write_len > 1:
            RAM[write_addr + 2] = (write_val >> 16) & 0xff
            RAM[write_addr + 3] = (write_val >> 24) & 0xff
        if write_len > 2:
            RAM[write_addr + 4] = write_val2 & 0xff
            RAM[write_addr + 5] = (write_val2 >> 8) & 0xff
            RAM[write_addr + 6] = (write_val2 >> 16) & 0xff
            RAM[write_addr + 7] = (write_val2 >> 24) & 0xff
        if write_len > 3:
            RAM[write_addr + 8] = write_val3 & 0xff
            RAM[write_addr + 9] = (write_val3 >> 8) & 0xff
            RAM[write_addr + 10] = (write_val3 >> 16) & 0xff
            RAM[write_addr + 11] = (write_val3 >> 24) & 0xff
            RAM[write_addr + 12] = write_val4 & 0xff
            RAM[write_addr + 13] = (write_val4 >> 8) & 0xff
            RAM[write_addr + 14] = (write_val4 >> 16) & 0xff
            RAM[write_addr + 15] = (write_val4 >> 24) & 0xff

        if read_len == 0: await send_instr(dut, InstructionLBU(a2, x0, read_addr-RAM_BASE).encode())
        elif read_len == 1: await send_instr(dut, InstructionLHU(a2, x0, read_addr-RAM_BASE).encode())
        elif read_len == 2: await send_instr(dut, InstructionLW(a2, x0, read_addr-RAM_BASE).encode())
        elif read_len == 3: await send_instr(dut, encode_lw2(a2, x0, read_addr-RAM_BASE))
        else: await send_instr(dut, encode_lw4(a2, x0, read_addr-RAM_BASE))
        assert await read_reg(dut, a2, read_len >= 3, read_len == 4) == read_val
        if read_len > 2:
            assert await read_reg(dut, a3) == read_val2
        if read_len > 3:
            assert await read_reg(dut, a4) == read_val3
            assert await read_reg(dut, a5) == read_val4

    for i in range(400):
        if random.randint(0, 1) == 0:
            read_len = random.randint(0,4)
            read_addr = random.randint(0,RAM_SIZE - (1 << read_len)) & mask[read_len]
            if read_len == 0: await send_instr(dut, InstructionLB(a0, x0, read_addr-RAM_BASE).encode())
            elif read_len == 1: await send_instr(dut, InstructionLH(a0, x0, read_addr-RAM_BASE).encode())
            elif read_len == 2: await send_instr(dut, InstructionLW(a0, x0, read_addr-RAM_BASE).encode())
            elif read_len == 3: await send_instr(dut, encode_lw2(a0, x0, read_addr-RAM_BASE))
            else: await send_instr(dut, encode_lw4(a0, x0, read_addr-RAM_BASE))
            read_val = await read_reg(dut, a0, read_len >= 3)
            assert (read_val & 0xFF) == RAM[read_addr]
            if read_len > 0: assert ((read_val >> 8) & 0xFF) == RAM[read_addr+1]
            if read_len > 1:
                assert ((read_val >> 16) & 0xFF) == RAM[read_addr+2]
                assert ((read_val >> 24) & 0xFF) == RAM[read_addr+3]
            if read_len > 2:
                assert await read_reg(dut, a1) == RAM[read_addr+7] << 24 | RAM[read_addr+6] << 16 | RAM[read_addr+5] << 8 | RAM[read_addr+4]
            if read_len > 3:
                assert await read_reg(dut, a2) == RAM[read_addr+11] << 24 | RAM[read_addr+10] << 16 | RAM[read_addr+9] << 8 | RAM[read_addr+8]
                assert await read_reg(dut, a3) == RAM[read_addr+15] << 24 | RAM[read_addr+14] << 16 | RAM[read_addr+13] << 8 | RAM[read_addr+12]
        else:
            write_len = random.randint(0,2)
            write_addr = random.randint(0,RAM_SIZE - (1 << write_len)) & mask[write_len]
            write_val = random.randint(0,0xffffffff)
            await send_instr(dut, InstructionLUI(x1, (write_val >> 12) + ((write_val >> 11) & 1)).encode())
            await send_instr(dut, InstructionADDI(x1, x1, (write_val & 0xfff) - (0x1000 if write_val & 0x800 else 0)).encode())

            if write_len == 0: await send_instr(dut, InstructionSB(x0, x1, write_addr-RAM_BASE).encode())
            elif write_len == 1: await send_instr(dut, InstructionSH(x0, x1, write_addr-RAM_BASE).encode())
            else: await send_instr(dut, InstructionSW(x0, x1, write_addr-RAM_BASE).encode())

            RAM[write_addr] = write_val & 0xff
            if write_len > 0: RAM[write_addr + 1] = (write_val >> 8) & 0xff
            if write_len > 1:
                RAM[write_addr + 2] = (write_val >> 16) & 0xff
                RAM[write_addr + 3] = (write_val >> 24) & 0xff

@cocotb.test(skip=slot in ["0p5x0p5", "0p5x1"])
async def test_stack_memory(dut):
    # Create a logger for this testbench
    logger = cocotb.log

    logger.info("Startup sequence...")

    # Start up
    await start_up(dut)

    RAM_SIZE = 3 * 1024
    RAM = [0]*RAM_SIZE
    await send_instr(dut, InstructionADDI(sp, x0, -0x800).encode())
    for i in range(0, RAM_SIZE, 4):
        await send_instr(dut, InstructionLUI(x1, (i >> 12) + ((i >> 11) & 1)).encode())
        await send_instr(dut, InstructionADDI(x1, x1, (i & 0xfff) - (0x1000 if i & 0x800 else 0)).encode())
        await send_instr(dut, InstructionSW(sp, x1, i-0x800).encode())
        RAM[i] = i & 0xff
        RAM[i+1] = i >> 8

    for i in range(0, RAM_SIZE, 4):
        await send_instr(dut, InstructionLW(x1, sp, i-0x800).encode())
        assert await read_reg(dut, x1) == i

    mask = [0xfff, 0xffe, 0xffc]
    for i in range(20):
        write_len = 2
        write_addr = random.randint(0,RAM_SIZE - (1 << write_len)) & mask[write_len]
        write_val = random.randint(0,0xffffffff)
        await send_instr(dut, InstructionLUI(x1, (write_val >> 12) + ((write_val >> 11) & 1)).encode())
        await send_instr(dut, InstructionADDI(x1, x1, (write_val & 0xfff) - (0x1000 if write_val & 0x800 else 0)).encode())
        await send_instr(dut, InstructionSW(sp, x1, write_addr-0x800).encode())

        read_len = write_len
        read_addr = write_addr
        read_val = write_val

        RAM[write_addr] = write_val & 0xff
        RAM[write_addr + 1] = (write_val >> 8) & 0xff
        RAM[write_addr + 2] = (write_val >> 16) & 0xff
        RAM[write_addr + 3] = (write_val >> 24) & 0xff

        await send_instr(dut, InstructionLW(x1, sp, read_addr-0x800).encode())
        assert await read_reg(dut, x1) == read_val

    for i in range(300):
        if random.randint(0, 1) == 0:
            read_len = 2
            read_addr = random.randint(0,RAM_SIZE - (1 << read_len)) & mask[read_len]
            await send_instr(dut, InstructionLW(x1, sp, read_addr-0x800).encode())
            read_val = await read_reg(dut, x1)
            assert (read_val & 0xFF) == RAM[read_addr]
            assert ((read_val >> 8) & 0xFF) == RAM[read_addr+1]
            assert ((read_val >> 16) & 0xFF) == RAM[read_addr+2]
            assert ((read_val >> 24) & 0xFF) == RAM[read_addr+3]
        else:
            write_len = 2
            write_addr = random.randint(0,RAM_SIZE - (1 << write_len)) & mask[write_len]
            write_val = random.randint(0,0xffffffff)
            await send_instr(dut, InstructionLUI(x1, (write_val >> 12) + ((write_val >> 11) & 1)).encode())
            await send_instr(dut, InstructionADDI(x1, x1, (write_val & 0xfff) - (0x1000 if write_val & 0x800 else 0)).encode())
            await send_instr(dut, InstructionSW(sp, x1, write_addr-0x800).encode())

            RAM[write_addr] = write_val & 0xff
            RAM[write_addr + 1] = (write_val >> 8) & 0xff
            RAM[write_addr + 2] = (write_val >> 16) & 0xff
            RAM[write_addr + 3] = (write_val >> 24) & 0xff

@cocotb.test()
async def test_bio_subword_access(dut):
    """BIO byte and halfword requests complete without accessing the device."""
    await start_up(dut)
    await load_val(dut, sp, 0x09000000)

    await send_instr(dut, InstructionLBU(a0, sp, 0x04).encode())
    assert await read_reg(dut, a0) == 0xFF

    fifo_word = 0x12345678
    await bio_config_write(dut, 0x10, fifo_word)
    await send_instr(dut, InstructionLHU(a0, sp, 0x20).encode())
    assert await read_reg(dut, a0) == 0xFFFF
    assert await bio_config_read(dut, 0x20) == fifo_word

    await load_val(dut, a0, 1)
    await send_instr(dut, InstructionSB(sp, a0, 0x38).encode())
    await send_instr(dut, InstructionSH(sp, a0, 0x00).encode())
    assert await bio_config_read(dut, 0x40) & 1 == 0
    assert await bio_config_read(dut, 0x00) == 0


@cocotb.test()
async def test_bio_core_memory(dut):
    # Create a logger for this testbench
    logger = cocotb.log

    logger.info("Startup sequence...")

    # Start up
    await start_up(dut)

    if slot == "0p5x0p5":
        CORES = 1
        RAM_SIZE = 1024
    elif slot == "1x1":
        CORES = 4
        RAM_SIZE = 4096
    else:
        CORES = 3
        RAM_SIZE = 2048

    for core in range(CORES):
        logger.info(f"Running the BIO memory test, {RAM_SIZE} bytes on core {core}...")

        RAM_BASE = 0x9008000 + 0x2000 * core
        RAM = [0]*RAM_SIZE
        await send_instr(dut, InstructionLUI(sp, (RAM_BASE >> 12) + 1).encode())
        await send_instr(dut, InstructionADDI(sp, sp, -0x800).encode())

        if RAM_SIZE == 4096:
            # Use different upper and lower halfwords at the same index in each bank.
            bank_words = (0x12345678, 0x9abcdef0)
            for bank, word in enumerate(bank_words):
                await load_val(dut, x1, word)
                await send_instr(dut, InstructionSW(sp, x1, (bank - 1) * 0x800).encode())
            for bank, word in enumerate(bank_words):
                await send_instr(dut, InstructionLW(x1, sp, (bank - 1) * 0x800).encode())
                assert await read_reg(dut, x1) == word, f"BIO core {core}, SRAM bank {bank}"

        for i in range(0, RAM_SIZE, 4):
            await send_instr(dut, InstructionLUI(x1, (i >> 12) + ((i >> 11) & 1)).encode())
            await send_instr(dut, InstructionADDI(x1, x1, (i & 0xfff) - (0x1000 if i & 0x800 else 0)).encode())
            await send_instr(dut, InstructionSW(sp, x1, i-0x800).encode())
            RAM[i] = i & 0xff
            RAM[i+1] = i >> 8

        for i in range(0, RAM_SIZE, 4):
            await send_instr(dut, InstructionLW(x1, sp, i-0x800).encode())
            assert await read_reg(dut, x1) == i

        mask = [0xfff, 0xffe, 0xffc]
        for i in range(20):
            write_len = 2
            write_addr = random.randint(0,RAM_SIZE - (1 << write_len)) & mask[write_len]
            write_val = random.randint(0,0xffffffff)
            await send_instr(dut, InstructionLUI(x1, (write_val >> 12) + ((write_val >> 11) & 1)).encode())
            await send_instr(dut, InstructionADDI(x1, x1, (write_val & 0xfff) - (0x1000 if write_val & 0x800 else 0)).encode())
            await send_instr(dut, InstructionSW(sp, x1, write_addr-0x800).encode())

            read_len = write_len
            read_addr = write_addr
            read_val = write_val

            RAM[write_addr] = write_val & 0xff
            RAM[write_addr + 1] = (write_val >> 8) & 0xff
            RAM[write_addr + 2] = (write_val >> 16) & 0xff
            RAM[write_addr + 3] = (write_val >> 24) & 0xff

            await send_instr(dut, InstructionLW(x1, sp, read_addr-0x800).encode())
            assert await read_reg(dut, x1) == read_val

        for i in range(300):
            if random.randint(0, 1) == 0:
                read_len = 2
                read_addr = random.randint(0,RAM_SIZE - (1 << read_len)) & mask[read_len]
                await send_instr(dut, InstructionLW(x1, sp, read_addr-0x800).encode())
                read_val = await read_reg(dut, x1)
                assert (read_val & 0xFF) == RAM[read_addr]
                assert ((read_val >> 8) & 0xFF) == RAM[read_addr+1]
                assert ((read_val >> 16) & 0xFF) == RAM[read_addr+2]
                assert ((read_val >> 24) & 0xFF) == RAM[read_addr+3]
            else:
                write_len = 2
                write_addr = random.randint(0,RAM_SIZE - (1 << write_len)) & mask[write_len]
                write_val = random.randint(0,0xffffffff)
                await send_instr(dut, InstructionLUI(x1, (write_val >> 12) + ((write_val >> 11) & 1)).encode())
                await send_instr(dut, InstructionADDI(x1, x1, (write_val & 0xfff) - (0x1000 if write_val & 0x800 else 0)).encode())
                await send_instr(dut, InstructionSW(sp, x1, write_addr-0x800).encode())

                RAM[write_addr] = write_val & 0xff
                RAM[write_addr + 1] = (write_val >> 8) & 0xff
                RAM[write_addr + 2] = (write_val >> 16) & 0xff
                RAM[write_addr + 3] = (write_val >> 24) & 0xff


@cocotb.test()
async def test_uart_tx_program(dut):
    # Create a logger for this testbench
    logger = cocotb.log

    logger.info("Startup sequence...")

    # Start up
    await start_up(dut)

    RAM_SIZE = 256 if slot == "0p5x0p5" else 512
    logger.info(f"Running the Scratch memory test for slot {slot}, {RAM_SIZE} bytes...")

    # Load UART TX program into core 0
    await load_bio_program(dut, 0x9000, "uart_tx.hex")

    await load_val(dut, sp, 0x9000000)

    # Set GPIO 3 to BIO
    await send_instr(dut, InstructionADDI(a0, x0, 0x8).encode())
    await send_instr(dut, InstructionSW(tp, a0, 0x34).encode())

    # Set quantum for core 0 to 115200 baud assuming 48MHz clock
    await load_val(dut, a0, ((48_000_000 * 256) // 115200) << 8)
    await send_instr(dut, InstructionSW(sp, a0, 0x50).encode())

    # Start core 0
    await send_instr(dut, InstructionADDI(a0, x0, 1).encode())
    await send_instr(dut, InstructionSW(sp, a0, 0x0).encode())

    # Wait for GPIO 3 to go high
    await start_nops(dut)
    for _ in range(200):
        await ClockCycles(dut.clk_PAD, 1)
        if dut.gpio_out.value[3] == 1:  # GPIO 3 corresponds to bit 3
            break
    else:
        assert False, "Timeout waiting for GPIO 3 to go high"
    await stop_nops()

    # Push data to UART TX FIFO
    for _ in range(5):
        uart_byte = random.randint(0, 255)
        await send_instr(dut, InstructionADDI(a0, x0, uart_byte).encode())
        await send_instr(dut, InstructionSW(sp, a0, 0x10).encode())

        # Wait for GPIO 3 to go low
        await start_nops(dut)
        for _ in range(1000):
            await ClockCycles(dut.clk_PAD, 1)
            if dut.gpio_out.value[3] == 0:  # GPIO 3 corresponds to bit 3
                break
        else:
            assert False, "Timeout waiting for GPIO 3 to go low"

        # Expect UART TX to transmit the byte
        bit_time = 8680
        await Timer(bit_time / 2, "ns")
        assert dut.gpio_out.value[3] == 0
        for i in range(8):
            await Timer(bit_time, "ns")
            assert dut.gpio_out.value[3] == (uart_byte & 1)
            uart_byte >>= 1
        await Timer(bit_time, "ns")
        assert dut.gpio_out.value[3] == 1

        await stop_nops()


@cocotb.test()
async def test_host_event_status(dut):
    # Create a logger for this testbench
    logger = cocotb.log

    logger.info("Startup sequence...")

    # Start up
    await start_up(dut)

    await load_val(dut, sp, 0x9000000)

    empty_events = 0x55000000
    event_mask = 0xFF000000
    assert await bio_config_read(dut, 0x40) & event_mask == empty_events

    for fifo in range(4):
        full_event = 1 << (25 + 2 * fifo)
        empty_event = 1 << (24 + 2 * fifo)
        tx_addr = 0x10 + 4 * fifo
        rx_addr = 0x20 + 4 * fifo
        values = [0xF1F00000 | (fifo << 8) | index for index in range(9)]

        # A single entry clears empty while leaving full clear.
        await bio_config_write(dut, tx_addr, values[0])
        expected_status = empty_events & ~empty_event
        assert await bio_config_read(dut, 0x40) & event_mask == expected_status

        # Fill the remaining entries and check the full flag.
        for value in values[1:]:
            await bio_config_write(dut, tx_addr, value)
        expected_status |= full_event
        assert await bio_config_read(dut, 0x40) & event_mask == expected_status

        # One pop clears full, and the final pop restores empty.
        assert await bio_config_read(dut, rx_addr) == values[0]
        expected_status &= ~full_event
        assert await bio_config_read(dut, 0x40) & event_mask == expected_status

        for value in values[1:]:
            assert await bio_config_read(dut, rx_addr) == value
        assert await bio_config_read(dut, 0x40) & event_mask == empty_events

    for event in range(24):
        await bio_config_write(dut, 0x38, 1 << event)  # Set the event
        assert await bio_config_read(dut, 0x40) == (empty_events | ((1 << (event + 1)) - 1))

    for event in range(24):
        await bio_config_write(dut, 0x3c, 1 << event)  # Clear the event
        assert await bio_config_read(dut, 0x40) == (empty_events | (0xFFFFFF & ~((1 << (event + 1)) - 1)))

@cocotb.test()
async def test_primes_via_event_fifo(dut):
    # Create a logger for this testbench
    logger = cocotb.log

    logger.info("Startup sequence...")

    # Start up
    await start_up(dut)

    # Core 0 generates primes on FIFO 1. Core 1 forwards one value to FIFO 2
    # for each event 1 notification from the host.
    await load_bio_program(dut, 0x9000, "primes.hex")
    if slot != "0p5x0p5":
        await load_bio_program(dut, 0xB000, "event.hex")

    await load_val(dut, sp, 0x9000000)

    logger.info("Starting BIO cores")
    await bio_config_write(dut, 0x0, 0x3)

    # Generate an independent reference list for comparison.
    expected_primes = []
    candidate = 2
    while len(expected_primes) < 200:
        if all(candidate % divisor for divisor in range(2, candidate)):
            expected_primes.append(candidate)
        candidate += 1

    for index, expected in enumerate(expected_primes):
        if slot != "0p5x0p5":
            # Event bit 1 is host-set at EVENT_SET (0x38).
            await bio_config_write(dut, 0x38, 1 << 1)

            # FIFO 2's level is bits 11:8 in FLEVEL.
            for _ in range(300):
                levels = int(await bio_config_read(dut, 0x0C))
                if ((levels >> 8) & 0xF) != 0:
                    break
            else:
                assert False, f"Timeout waiting for prime {index + 1} in FIFO 2"
            assert ((levels >> 8) & 0xF) == 1

            actual = int(await bio_config_read(dut, 0x28))
            assert actual == expected, f"Prime {index + 1}: expected {expected}, got {actual}"
            #print(f"Prime {index + 1}: expected {expected}, got {actual}")

            # Clear is the forwarder's acknowledgement that it wrote FIFO 2.
            # Wait for it before setting the same event for the next prime.
            for _ in range(100):
                status = int(await bio_config_read(dut, 0x40))
                if not status & (1 << 1):
                    break
            else:
                assert False, f"Timeout waiting for event 1 to clear after prime {index + 1}"
        else:
            # FIFO 1's level is bits 7:4 in FLEVEL.
            for _ in range(3000):
                levels = int(await bio_config_read(dut, 0x0C))
                if ((levels >> 4) & 0xF) != 0:
                    break
            else:
                assert False, f"Timeout waiting for prime {index + 1} in FIFO 1"

            actual = int(await bio_config_read(dut, 0x24))
            assert actual == expected, f"Prime {index + 1}: expected {expected}, got {actual}"
