# SPDX-FileCopyrightText: © 2025 Project Template Contributors
# SPDX-License-Identifier: Apache-2.0

"""Shared startup, QSPI, and instruction helpers for chip simulations."""

import random
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge, Timer
from riscvmodel.insn import InstructionADDI, InstructionLUI, InstructionLW, InstructionSW
from riscvmodel.regnames import a0, gp, sp, tp, x0


async def set_defaults(dut):
    dut.uart_rx.value = 1
    dut.gpio_in.value = "ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ"
    dut.prog_n.value = 1


async def start_clock(clock):
    """Start the clock"""
    c = Clock(clock, 20.832, "ns")
    cocotb.start_soon(c.start())


async def reset(clk, reset, dut, active_low=True):
    """Reset dut"""
    await Timer(200, "ns")

    cocotb.log.info("Reset asserted...")

    reset.value = not active_low
    await Timer(200, "ns")

    dut.qspi_data.value = 1
    await Timer(800, "ns")
    await RisingEdge(clk)

    reset.value = active_low
    await FallingEdge(clk)

    dut.qspi_data.value = "ZZZZ"

    cocotb.log.info("Reset deasserted.")

async def start_up(dut, *, start_clk=True):
    """Startup sequence"""
    await set_defaults(dut)
    if start_clk:
        await start_clock(dut.clk_PAD)
    await reset(dut.clk_PAD, dut.rst_n_PAD, dut)

    assert dut.bidir_PAD.value[6:0] == "1000011"

    await ClockCycles(dut.clk_PAD, 2)

    # Expect flash and RAM init
    await setup_flash(dut)
    await ClockCycles(dut.clk_PAD, 2)
    await setup_ram(dut, True)
    await ClockCycles(dut.clk_PAD, 2)
    await setup_ram(dut, False)
    await ClockCycles(dut.clk_PAD, 3)

    # Read starts at address 0
    await start_read(dut, 0)

def check_qspi_data_out(dut, val):
    assert dut.bidir_PAD.value[1] == (1 if val & 1 else 0)
    assert dut.bidir_PAD.value[2] == (1 if val & 2 else 0)
    assert dut.bidir_PAD.value[4] == (1 if val & 4 else 0)
    assert dut.bidir_PAD.value[5] == (1 if val & 8 else 0)

def get_qspi_data_out(dut):
    val = 0
    if dut.bidir_PAD.value[1] == 1: val |= 1
    if dut.bidir_PAD.value[2] == 1: val |= 2
    if dut.bidir_PAD.value[4] == 1: val |= 4
    if dut.bidir_PAD.value[5] == 1: val |= 8
    return val

def check_spi_data_out(dut, val):
    assert dut.bidir_PAD.value[1] == (1 if val & 1 else 0)
    assert dut.bidir_PAD.value[2] == 0 # Pulled down

def set_qspi_data(dut, val):
    dut.qspi_data.value = val

async def setup_flash(dut):
    assert dut.bidir_PAD.value[0] == 0
    assert dut.bidir_PAD.value[6] == 1
    assert dut.bidir_PAD.value[3] == 0

    # Reset
    cmd = 0xFF
    for i in range(8):
        check_spi_data_out(dut, (1 if cmd & 0x80 else 0))
        await ClockCycles(dut.clk_PAD, 1, False)
        assert dut.bidir_PAD.value[0] == 0
        assert dut.bidir_PAD.value[6] == 1
        assert dut.bidir_PAD.value[3] == 1
        check_spi_data_out(dut, (1 if cmd & 0x80 else 0))
        cmd <<= 1
        await ClockCycles(dut.clk_PAD, 1, False)
        assert dut.bidir_PAD.value[0] == (0 if i < 7 else 1)
        assert dut.bidir_PAD.value[6] == 1
        assert dut.bidir_PAD.value[3] == 0

    for _ in range(2):
        await ClockCycles(dut.clk_PAD, 1, False)
        assert dut.bidir_PAD.value[0] == 1
        assert dut.bidir_PAD.value[6] == 1
        assert dut.bidir_PAD.value[3] == 0

    await ClockCycles(dut.clk_PAD, 1, False)
    assert dut.bidir_PAD.value[0] == 0
    assert dut.bidir_PAD.value[6] == 1
    assert dut.bidir_PAD.value[3] == 0

    # Command
    cmd = 0xEB
    for i in range(8):
        check_spi_data_out(dut, (1 if cmd & 0x80 else 0))
        await ClockCycles(dut.clk_PAD, 1, False)
        assert dut.bidir_PAD.value[0] == 0
        assert dut.bidir_PAD.value[6] == 1
        assert dut.bidir_PAD.value[3] == 1
        check_spi_data_out(dut, (1 if cmd & 0x80 else 0))
        cmd <<= 1
        await ClockCycles(dut.clk_PAD, 1, False)
        assert dut.bidir_PAD.value[0] == 0
        assert dut.bidir_PAD.value[6] == 1
        assert dut.bidir_PAD.value[3] == 0

    # Address
    addr = 0
    for i in range(6):
        check_qspi_data_out(dut, (addr >> (20 - i * 4)) & 0xF)
        await ClockCycles(dut.clk_PAD, 1, False)
        assert dut.bidir_PAD.value[0] == 0
        assert dut.bidir_PAD.value[6] == 1
        assert dut.bidir_PAD.value[3] == 1
        check_qspi_data_out(dut, (addr >> (20 - i * 4)) & 0xF)
        await ClockCycles(dut.clk_PAD, 1, False)
        assert dut.bidir_PAD.value[0] == 0
        assert dut.bidir_PAD.value[6] == 1
        assert dut.bidir_PAD.value[3] == 0

    # Continuous read
    for i in range(2):
        check_qspi_data_out(dut, 0xA)
        await ClockCycles(dut.clk_PAD, 1, False)
        assert dut.bidir_PAD.value[0] == 0
        assert dut.bidir_PAD.value[6] == 1
        assert dut.bidir_PAD.value[3] == 1
        check_qspi_data_out(dut, 0xA)
        await ClockCycles(dut.clk_PAD, 1, False)
        assert dut.bidir_PAD.value[0] == 0
        assert dut.bidir_PAD.value[6] == 1
        assert dut.bidir_PAD.value[3] == 0

    for i in range(8):
        await ClockCycles(dut.clk_PAD, 1, False)
        assert dut.bidir_PAD.value[0] == 0
        assert dut.bidir_PAD.value[6] == 1
        assert dut.bidir_PAD.value[3] == 1
        if i == 7:
            break
        await ClockCycles(dut.clk_PAD, 1, False)
        assert dut.bidir_PAD.value[0] == 0
        assert dut.bidir_PAD.value[6] == 1
        assert dut.bidir_PAD.value[3] == 0

async def setup_ram(dut, ram_a):
    assert dut.bidir_PAD.value[0] == 1
    assert dut.bidir_PAD.value[6] == (0 if ram_a else 1)
    assert dut.bidir_PAD.value[7] == (1 if ram_a else 0)
    assert dut.bidir_PAD.value[3] == 0

    # Command
    cmd = 0x35
    for i in range(8):
        check_spi_data_out(dut, (1 if cmd & 0x80 else 0))
        await ClockCycles(dut.clk_PAD, 1, False)
        assert dut.bidir_PAD.value[0] == 1
        assert dut.bidir_PAD.value[6] == (0 if ram_a else 1)
        assert dut.bidir_PAD.value[7] == (1 if ram_a else 0)
        assert dut.bidir_PAD.value[3] == 1
        check_spi_data_out(dut, (1 if cmd & 0x80 else 0))
        cmd <<= 1
        if i == 7:
            break
        await ClockCycles(dut.clk_PAD, 1, False)
        assert dut.bidir_PAD.value[0] == 1
        assert dut.bidir_PAD.value[6] == (0 if ram_a else 1)
        assert dut.bidir_PAD.value[7] == (1 if ram_a else 0)
        assert dut.bidir_PAD.value[3] == 0

select = None

def check_selected(dut):
    assert dut.bidir_PAD.value[0] == (0 if "FLASH" == select else 1)
    assert dut.bidir_PAD.value[6] == (0 if "RAM A" == select else 1)
    assert dut.bidir_PAD.value[7] == (0 if "RAM B" == select else 1)

def is_selected(dut):
    if "FLASH" == select: return dut.bidir_PAD.value[0] == 0
    if "RAM A" == select: return dut.bidir_PAD.value[6] == 0
    if "RAM B" == select: return dut.bidir_PAD.value[7] == 0
    return False

async def start_read(dut, addr, allow_interrupt=False):
    global select

    if addr is None:
        select = "FLASH"
    elif addr >= 0x1800000:
        select = "RAM B"
    elif addr >= 0x1000000:
        select = "RAM A"
    else:
        select = "FLASH"

    check_selected(dut)
    assert dut.bidir_PAD.value[3] == 0

    if select != "FLASH":
        # Command
        cmd = 0x0B
        for i in range(2):
            await ClockCycles(dut.clk_PAD, 1)
            check_selected(dut)
            assert dut.bidir_PAD.value[3] == 1
            check_qspi_data_out(dut, (cmd & 0xF0) >> 4)
            cmd <<= 4
            await ClockCycles(dut.clk_PAD, 1)
            check_selected(dut)
            assert dut.bidir_PAD.value[3] == 0

    # Address
    for i in range(6):
        await ClockCycles(dut.clk_PAD, 1)
        if allow_interrupt and not is_selected(dut): return False
        check_selected(dut)
        assert dut.bidir_PAD.value[3] == 1
        if addr is not None:
            check_qspi_data_out(dut, (addr >> (20 - i * 4)) & 0xF)
        await ClockCycles(dut.clk_PAD, 1)
        if allow_interrupt and not is_selected(dut): return False
        check_selected(dut)
        assert dut.bidir_PAD.value[3] == 0

    # Dummy
    if select == "FLASH":
        for i in range(2):
            await ClockCycles(dut.clk_PAD, 1)
            if allow_interrupt and not is_selected(dut): return False
            check_selected(dut)
            assert dut.bidir_PAD.value[3] == 1
            check_qspi_data_out(dut, 0xA)
            await ClockCycles(dut.clk_PAD, 1)
            if allow_interrupt and not is_selected(dut): return False
            check_selected(dut)
            assert dut.bidir_PAD.value[3] == 0

    for i in range(4):
        await ClockCycles(dut.clk_PAD, 1)
        if allow_interrupt and not is_selected(dut): return False
        check_selected(dut)
        assert dut.bidir_PAD.value[3] == 1
        await ClockCycles(dut.clk_PAD, 1)
        if allow_interrupt and not is_selected(dut): return False
        check_selected(dut)
        assert dut.bidir_PAD.value[3] == 0

    return True

async def start_write(dut, addr):
    global select

    if addr >= 0x1800000:
        select = "RAM B"
    else:
        select = "RAM A"

    check_selected(dut)
    assert dut.bidir_PAD.value[3] == 0
    dut.qspi_data.value = "ZZZZ"

    # Command
    cmd = 0x02
    for i in range(2):
        await ClockCycles(dut.clk_PAD, 1, False)
        check_selected(dut)
        assert dut.bidir_PAD.value[3] == 1
        check_qspi_data_out(dut, (cmd & 0xF0) >> 4)
        cmd <<= 4
        await ClockCycles(dut.clk_PAD, 1, False)
        check_selected(dut)
        assert dut.bidir_PAD.value[3] == 0

    # Address
    for i in range(6):
        await ClockCycles(dut.clk_PAD, 1, False)
        check_selected(dut)
        assert dut.bidir_PAD.value[3] == 1
        check_qspi_data_out(dut, (addr >> (20 - i * 4)) & 0xF)
        await ClockCycles(dut.clk_PAD, 1, False)
        check_selected(dut)
        assert dut.bidir_PAD.value[3] == 0

nibble_shift_order = [4, 0, 12, 8, 20, 16, 28, 24]

async def send_instr(dut, data, ok_to_exit=False, allow_long_delay=False):
    instr_len = 8 if (data & 3) == 3 else 4
    for i in range(instr_len):
        set_qspi_data(dut, (data >> (nibble_shift_order[i])) & 0xF)
        await ClockCycles(dut.clk_PAD, 1)
        for _ in range(400 if allow_long_delay else 20):
            if ok_to_exit and not is_selected(dut):
                return
            check_selected(dut)
            if dut.bidir_PAD.value[3] == 0:
                await ClockCycles(dut.clk_PAD, 1)
            else:
                break
        assert dut.bidir_PAD.value[3] == 1
        await ClockCycles(dut.clk_PAD, 1)
        assert dut.bidir_PAD.value[3] == 0
        if i != instr_len - 1:
            if ok_to_exit and not is_selected(dut):
                return
            check_selected(dut)

async def expect_store(dut, addr, bytes=4, allow_long_delay=False, allow_interrupt=False):
    global select

    val = 0
    for i in range(12):
        if addr >= 0x1800000:
            select = "RAM B"
        else:
            select = "RAM A"

        if is_selected(dut):
            await start_write(dut, addr)
            for j in range(bytes*2):
                await ClockCycles(dut.clk_PAD, 1, False)
                check_selected(dut)
                if j > 0 and (j % 8) == 0:
                    await ClockCycles(dut.clk_PAD, 1, False)
                    check_selected(dut)
                    assert dut.bidir_PAD.value[3] == 0
                    await ClockCycles(dut.clk_PAD, 1, False)
                assert dut.bidir_PAD.value[3] == 1
                val |= get_qspi_data_out(dut) << (nibble_shift_order[j % 8])
                await ClockCycles(dut.clk_PAD, 1, False)
                if j != bytes*2-1:
                    check_selected(dut)
                else:
                    assert not is_selected(dut)
                assert dut.bidir_PAD.value[3] == 0
            await ClockCycles(dut.clk_PAD, 1, False)
            assert not is_selected(dut)
            break
        elif dut.bidir_PAD.value[0] == 0:
            select = "FLASH"
            await send_instr(dut, 0x0001, True, allow_long_delay)
        else:
            await ClockCycles(dut.clk_PAD, 1, False)
    else:
        assert False

    for i in range(8):
        await ClockCycles(dut.clk_PAD, 1)
        if dut.bidir_PAD.value[0] == 0:
            if hasattr(dut.uut, "tt"):
                interrupted = not await start_read(dut, dut.uut.tt.i_tinyqv.instr_addr.value.to_unsigned() * 2, allow_interrupt)
            else:
                interrupted = not await start_read(dut, None, allow_interrupt)
            if interrupted:
                allow_interrupt = False
            else:
                break
    else:
        assert False

    return val

async def read_reg(dut, reg, allow_long_delay=False, allow_long_delay_before=False):
    offset = random.randint(-0x400, 0x3FF)
    instr = InstructionSW(gp, reg, offset).encode()
    await send_instr(dut, instr, False, allow_long_delay_before)

    return await expect_store(dut, 0x1000400 + offset, 4, allow_long_delay)

send_nops = True
nop_task = None

async def nops_loop(dut):
    while send_nops:
        await send_instr(dut, InstructionADDI(x0, x0, 0).encode())

async def start_nops(dut):
    global send_nops, nop_task
    send_nops = True
    nop_task = cocotb.start_soon(nops_loop(dut))

    # This ensures that the nop task is actually started, so that it can be instantly stopped.
    await Timer(2, "ps")

async def stop_nops():
    global send_nops, nop_task
    send_nops = False
    # Cocotb cancels any feeder still running when a test ends.
    if nop_task is not None and not nop_task.cancelled():
        await nop_task
    nop_task = None

async def load_val(dut, reg, val):
    value_upper = ((val + 0x800) >> 12) & 0xFFFFF
    value_lower = val & 0xfff
    if value_lower >= 0x800:
        value_lower -= 0x1000

    await send_instr(dut, InstructionLUI(reg, value_upper).encode())
    await send_instr(dut, InstructionADDI(reg, reg, value_lower).encode())

async def read_byte(dut, reg, expected_val):
  await send_instr(dut, InstructionSW(tp, reg, 0x18).encode())

  await start_nops(dut)
  for i in range(240):
      if dut.debug_uart_tx.value == 0:
          break
      else:
          await Timer(5, "ns")
  assert dut.debug_uart_tx.value == 0
  bit_time = 1000
  await Timer(bit_time / 2, "ns")
  assert dut.debug_uart_tx.value == 0
  for i in range(8):
      await Timer(bit_time, "ns")
      assert dut.debug_uart_tx.value == (expected_val & 1)
      expected_val >>= 1
  await Timer(bit_time, "ns")
  assert dut.debug_uart_tx.value == 1

  await stop_nops()


async def load_bio_program(dut, addr, hex_file):
    await load_val(dut, sp, 0x9000000 + addr)
    addr = 0
    even = False
    with (Path(__file__).resolve().parent / hex_file).open() as f:
        for line in f:
            if even:
                data = data | (int(line.strip(), 16) << 16)
                await load_val(dut, a0, data)
                await send_instr(dut, InstructionSW(sp, a0, addr).encode())  # apb_write(dut, addr, data, 2)
                addr += 4
            else:
                data = int(line.strip(), 16)
            even = not even


async def bio_config_read(dut, addr):
    await send_instr(dut, InstructionLW(a0, sp, addr).encode())
    return await read_reg(dut, a0)

async def bio_config_write(dut, addr, value):
    await load_val(dut, a0, value)
    await send_instr(dut, InstructionSW(sp, a0, addr).encode())
