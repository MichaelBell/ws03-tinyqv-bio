# SPDX-FileCopyrightText: © 2025 Toivo Henningsson
# SPDX-License-Identifier: Apache-2.0

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from chip_top_tb import slot
from tqv import TinyQV

# When submitting your design, change this to the peripheral number
# in peripherals.v.  e.g. if your design is i_user_peri05, set this to 5.
# The peripheral number is not used by the test harness.
PERIPHERAL_NUM = 5

INTERFACE_REGISTER_SHIFT = 0
USE_EXT_AMP = 1

def read_pwm_out(dut):
	data = dut.gpio_out.value.to_unsigned()
	assert data == 0 or data == 0xFFFFFFFF
	return data != 0

async def read_pwm_run(dut, level, max_len=64):
	n = 0
	while (read_pwm_out(dut) == level):
		await ClockCycles(dut.clk_PAD, 1)
		n += 1
		assert n <= max_len

	return n

async def read_pwm_duty(dut, aligned = False, max_period=64):
	if not aligned:
		await read_pwm_run(dut, False) # wait for PWM to go high
		await read_pwm_run(dut, True) # wait for falling edge

	n_low = await read_pwm_run(dut, False)
	n_high = await read_pwm_run(dut, True)

	return n_high, n_low + n_high

def remap_addr(addr):
	channel = addr & 3
	field = addr >> 2
	return (((channel << 3) | (field&7)) << 1) | ((field&8)>>3)

READ_SEL_HIGH = 16
CMD_READ = 8
CMD_WRITE = 4
CMD_DATA_HIGH = 2
CMD_DATA_LOW = 1

READ_WAITING = 32

reg_bits = [16, 8, 8, 8, 8, 16, 13, 13, 12, 13, 16]

async def reg_write(tqv, addr, value):
	if reg_bits[addr>>2] + INTERFACE_REGISTER_SHIFT > 16:
		await tqv.write_word_reg(remap_addr(addr), value << INTERFACE_REGISTER_SHIFT)
	else:
		await tqv.write_hword_reg(remap_addr(addr), value << INTERFACE_REGISTER_SHIFT)

async def reg_read(tqv, addr):
	if reg_bits[addr>>2] + INTERFACE_REGISTER_SHIFT > 16:
		return await tqv.read_word_reg(remap_addr(addr)) >> INTERFACE_REGISTER_SHIFT
	else:
		return await tqv.read_hword_reg(remap_addr(addr)) >> INTERFACE_REGISTER_SHIFT


@cocotb.test()
async def test_project(dut):
	dut._log.info("Start")

	# Interact with your design's registers through this TinyQV class.
	# This will allow the same test to be run when your design is integrated
	# with TinyQV - the implementation of this class will be replaces with a
	# different version that uses Risc-V instructions instead of the SPI test
	# harness interface to read and write the registers.
	tqv = TinyQV(dut, PERIPHERAL_NUM)

	# Reset
	await tqv.reset()

	dut._log.info("Test project behavior: PWL Synth")

	nbits = [16, 8, 8, 8, 8, 16]

	dut._log.info("Check initial PWM output")
	await ClockCycles(dut.clk_PAD, 100)
	# Check that PWM output stays at zero level, at expected period
	n_high, n_total = await read_pwm_duty(dut)
	assert n_total == 64
	assert n_high == 32
	n_high_0, n_total_0 = n_high, n_total
	for i in range(9):
		n_high, n_total = await read_pwm_duty(dut, True)
		assert (n_high, n_total) == (n_high_0, n_total_0)

	for ext_amp in range(1+USE_EXT_AMP):
		if (ext_amp == 1): dut._log.info("Check again with ext_amp enabled:")
		await reg_write(tqv, 4*9+2, ext_amp<<13) # cfg

		# Write and read back top bits of detune_counter just to put a nonzero value into read_msbs_reg
		await reg_write(tqv, 4*10+1, 0x4000)
		await reg_read(tqv, 4*10+1)

		# Test register write and read back
		dut._log.info("Test register write and read back")
		await ClockCycles(dut.clk_PAD, 4)
		for i in range(24):
			#print("i =", i)
			data_in = (0x1234 + i*0x1111)&0xffff
			await reg_write(tqv, i, data_in)
			if i < 20:
				data_out = await reg_read(tqv, i)
				nb = nbits[i>>2]
				if (i>>2) == 1 and ext_amp == 0: nb = 6
				expected = data_in & ((1 << nb) - 1)
				#print("data_out =", hex(data_out), "expected =", hex(expected))
				assert data_out == expected

		# Test reading back the registers again
		dut._log.info("Test reading back the registers again")
		for i in range(20):
			#print("i =", i)
			data_in = (0x1234 + i*0x1111)&0xffff
			data_out = await reg_read(tqv, i)
			nb = nbits[i>>2]
			if (i>>2) == 1 and ext_amp == 0: nb = 6
			expected = data_in & ((1 << nb) - 1)
			#print("data_out =", hex(data_out), "expected =", hex(expected))
			assert data_out == expected

		# Check that not all PWM output samples remain at the zero level now that the amp registers are nonzero
		dut._log.info("Check PWM output when synth is running")
		ok = False
		for i in range(10):
			n_high, n_total = await read_pwm_duty(dut, i > 0)
			#print("n_high =", n_high)
			assert n_total == n_total_0
			if n_high != n_high_0: ok = True
		assert ok

	ext_amp = 0
	await reg_write(tqv, 4*9+2, ext_amp << 13) # cfg

	# Apply sweep values
	dut._log.info("Apply sweeps")
	sweeps = [
		# Period and amplitude sweeps
		((16|1)<<8) | ((7 << 4)|1),
		(( 0|0)<<8) | ((0 << 4)|1),
		((16|1)<<8) | ((0 << 4)|0),
		(( 0|1)<<8) | ((7 << 4)|1),
		# PWM offset and slope sweeps
		(( 0|1)<<8) | ((3<<5)| 0|1),
		(( 0|1)<<8) | ((2<<5)|16|1),
		((16|0)<<8) | ((1<<5)| 0|1),
		((16|1)<<8) | ((0<<5)| 0|1),
	]
	sweep_dirs = [
		-1,  0, -1,  1,
		 1, -1,  0,  1,
		 1,  0,  1,  1,
		 1, -1,  0, -1,
		 1,  1,  0, -1
	]
	for (i, sweep) in enumerate(sweeps):
		await reg_write(tqv, 24+i, sweep)

	# Check that not all PWM output samples remain at the zero level now that the amp registers are nonzero
	dut._log.info("Check PWM output again and wait for sweeps to take effect")
	ok = False
	for i in range(32):
		n_high, n_total = await read_pwm_duty(dut, i > 0)
		#print("n_high =", n_high)
		assert n_total == n_total_0
		if n_high != n_high_0: ok = True
	assert ok

	dut._log.info("Check effect of sweeps")
	for (i, dir) in enumerate(sweep_dirs):
		data_in = (0x1234 + i*0x1111)&0xffff
		data_out = await reg_read(tqv, i)
		nb = nbits[i>>2]
		if (i>>2) == 1 and ext_amp == 0: nb = 6
		expected = data_in & ((1 << nb) - 1)
		if   dir == 0: assert data_out == expected
		elif dir  < 0: assert data_out  < expected
		elif dir  > 0: assert data_out  > expected

	# restore sweeps to zero
	for (i, sweep) in enumerate(sweeps):
		await reg_write(tqv, 24+i, 0)

	dut._log.info("Check PWM output when all amplitudes are zero")

	# Restore the amp registers to zero
	for i in range(4): await reg_write(tqv, 4+i, 0)
	await ClockCycles(dut.clk_PAD, 64) # wait for amps to take effect

	# Check that the PWM output samples are back at the zero level
	for i in range(10):
		n_high, n_total = await read_pwm_duty(dut, i > 0)
		assert (n_high, n_total) == (n_high_0, n_total_0)

	dut._log.info("Write and read back detune_counter")
	detune_counter = 0x98765432
	for i in range(2):
		if i == 1:
			dut._log.info("Turn off detune_counter incrementation")
			await reg_write(tqv, 4*9+2, 0) # cfg

		await reg_write(tqv, 4*10, detune_counter & 0xffff)
		await reg_write(tqv, 4*10+1, (detune_counter>>16) & 0xffff)
		dut._log.info("Wrote detune_counter = " + hex(detune_counter))
		dc_read = (await reg_read(tqv, 4*10)) | ((await reg_read(tqv, 4*10+1))<<16)
		dut._log.info("Read detune_counter = " + hex(dc_read))

		if i == 1: assert dc_read == detune_counter

	assert not await tqv.is_interrupt_asserted()


async def read_stereo_pwm_high_clocks(dut, period):
	left_high = right_high = 0
	for _ in range(period):
		await FallingEdge(dut.clk_PAD)
		pads = dut.bidir_PAD.value
		left_high += int(pads[46])
		right_high += int(pads[47])
	return left_high, right_high


@cocotb.test(skip=slot == "0p5x0p5")
async def test_stereo_audio_pads(dut):
	"""Check stereo sample playback on Bidir[46] and Bidir[47]."""
	tqv = TinyQV(dut, PERIPHERAL_NUM)
	await tqv.reset(gpio_outputs=0)

	pwm_period = 64
	await tqv.write_hword_reg(0x23, 0b11)  # cfg: stereo_en and stereo_pos_en
	await ClockCycles(dut.clk_PAD, 4 * pwm_period)
	# The pads use different PWM duty cycles at silence in stereo mode.
	silence = await read_stereo_pwm_high_clocks(dut, pwm_period)

	await tqv.write_reg(0x02, 63)  # amp[0]
	await tqv.write_reg(0x06, 0)  # slope_f[0]: zero mask for sample playback

	orion_wave = (1 << 8) | (1 << 3)  # wf1 and wf0
	for stereo_pos, active in ((0, 0), (4, 1)):
		muted = 1 - active
		await tqv.write_hword_reg(0x0a, orion_wave | (stereo_pos << 4))  # mode[0]
		for sample in (16, -16):
			# The Orion Wave multiplies slope_r[0] by 3 modulo 64.
			await tqv.write_reg(0x04, (sample * 43) & 63)
			await ClockCycles(dut.clk_PAD, 4 * pwm_period)

			for _ in range(4):
				high_clocks = await read_stereo_pwm_high_clocks(dut, pwm_period)
				assert high_clocks[muted] == silence[muted], (
					f"Bidir[{46 + muted}] changed from {silence[muted]} to {high_clocks[muted]} high clocks"
				)
				assert 0 < high_clocks[active] < pwm_period
				assert (high_clocks[active] - silence[active]) * sample > 0, (
					f"Bidir[{46 + active}] changed from {silence[active]} to {high_clocks[active]} "
					f"high clocks with sample {sample}"
				)
