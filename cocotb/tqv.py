"""Drive TinyQV peripheral registers through instructions fetched over QSPI."""

from riscvmodel import csrnames
from riscvmodel.insn import (
    InstructionADDI,
    InstructionCSRRS,
    InstructionLBU,
    InstructionLHU,
    InstructionLW,
    InstructionSB,
    InstructionSH,
    InstructionSW,
)
from riscvmodel.regnames import a1, tp, x0

import chip_top_utils


class TinyQV:
    """Access a TinyQV peripheral by its register and GPIO mux number."""

    def __init__(self, dut, peripheral_num):
        self.dut = dut
        self.peripheral_num = peripheral_num
        if 0 <= peripheral_num < 8:
            self.base_address = peripheral_num * 0x40
        elif 16 <= peripheral_num < 20:
            self.base_address = 0x400 + (peripheral_num - 16) * 0x10
        else:
            raise ValueError(f"No TinyQV peripheral numbered {peripheral_num}")
        self._clock_started = False

    async def reset(self, initial_ui_in=0, *, gpio_outputs=None):
        """Boot and route GPIOs selected by the output mask (all pins by default).

        Drive the remaining pins from the corresponding bits of initial_ui_in.
        """
        await chip_top_utils.stop_nops()
        await chip_top_utils.start_up(self.dut, start_clk=not self._clock_started)
        self._clock_started = True

        gpio_count = len(self.dut.gpio_in)
        if gpio_outputs is None:
            gpio_outputs = (1 << gpio_count) - 1

        # The chip shares its input and output pads. Only drive the inputs
        # from the testbench, and program the output enables before doing so.
        await chip_top_utils.load_val(self.dut, a1, gpio_outputs)
        await chip_top_utils.send_instr(self.dut, InstructionSW(tp, a1, 0x48).encode())
        await chip_top_utils.send_instr(
            self.dut, InstructionADDI(a1, x0, self.peripheral_num).encode()
        )
        for gpio in range(gpio_count):
            if gpio_outputs & (1 << gpio):
                await chip_top_utils.send_instr(
                    self.dut, InstructionSB(tp, a1, 0x60 + gpio).encode()
                )

        self.dut.gpio_in.value = "".join(
            "Z" if gpio_outputs & (1 << gpio) else str((initial_ui_in >> gpio) & 1)
            for gpio in reversed(range(gpio_count))
        )
        await chip_top_utils.start_nops(self.dut)

    async def terminate(self):
        await chip_top_utils.stop_nops()        

    async def _write_reg(self, reg, value, store, sync):
        await chip_top_utils.stop_nops()
        if store is InstructionSB:
            await chip_top_utils.send_instr(self.dut, InstructionADDI(a1, x0, value).encode())
        else:
            await chip_top_utils.load_val(self.dut, a1, value)
        await chip_top_utils.send_instr(self.dut, store(tp, a1, self.base_address + reg).encode())

        if sync:
            # Wait for a subsequent store to complete before returning.
            assert await chip_top_utils.read_reg(self.dut, a1) == value

        await chip_top_utils.start_nops(self.dut)

    async def _read_reg(self, reg, load):
        await chip_top_utils.stop_nops()
        await chip_top_utils.send_instr(self.dut, load(a1, tp, self.base_address + reg).encode())
        value = await chip_top_utils.read_reg(self.dut, a1, allow_long_delay=True)
        await chip_top_utils.start_nops(self.dut)
        return value

    async def write_reg(self, reg, value, sync=True):
        """Write a byte. With sync=False, return before the store completes."""
        await self._write_reg(reg, value, InstructionSB, sync)

    async def read_reg(self, reg):
        """Read an unsigned byte."""
        return await self._read_reg(reg, InstructionLBU)

    async def write_byte_reg(self, reg, value, sync=True):
        await self.write_reg(reg, value, sync)

    async def read_byte_reg(self, reg):
        return await self.read_reg(reg)

    async def write_hword_reg(self, reg, value, sync=True):
        await self._write_reg(reg, value, InstructionSH, sync)

    async def read_hword_reg(self, reg):
        return await self._read_reg(reg, InstructionLHU)

    async def write_word_reg(self, reg, value, sync=True):
        await self._write_reg(reg, value, InstructionSW, sync)

    async def read_word_reg(self, reg):
        return await self._read_reg(reg, InstructionLW)

    async def is_interrupt_asserted(self):
        """Check the peripheral's primary interrupt (RX for UART and USB CDC)."""
        if self.peripheral_num not in (2, 4, 7):
            return False

        await chip_top_utils.stop_nops()
        await chip_top_utils.send_instr(self.dut, InstructionCSRRS(a1, x0, csrnames.mip).encode())
        value = await chip_top_utils.read_reg(self.dut, a1)
        await chip_top_utils.start_nops(self.dut)
        return bool(value & (1 << (16 + self.peripheral_num)))
