# SPDX-FileCopyrightText: © 2025 Project Template Contributors
# SPDX-License-Identifier: Apache-2.0

"""Build the chip testbench and run the selected cocotb modules."""

import os
import re
from pathlib import Path

from cocotb_tools.runner import get_runner

sim = os.getenv("SIM", "icarus")
gl = os.getenv("GL", False)
pdk_root = os.getenv("PDK_ROOT", Path(__file__).resolve().parent / "../gf180mcu")
pdk = os.getenv("PDK", "gf180mcuD")
scl = os.getenv("SCL", "gf180mcu_as_sc_mcu7t3v3")
pad = os.getenv("PAD", "gf180mcu_ocd_io")
sram = os.getenv("SRAM", "gf180mcu_ocd_ip_sram")
slot = os.getenv("SLOT", "1x1")

hdl_toplevel = "tb_top"


def patch_model(source, build_dir, *patches):
    model = source.read_text()
    for pattern, replacement in patches:
        model, count = re.subn(pattern, replacement, model, flags=re.MULTILINE)
        if count != 1:
            raise ValueError(f"Expected one match for {pattern!r} in {source}, got {count}")

    build_dir.mkdir(parents=True, exist_ok=True)
    patched_source = build_dir / source.name
    patched_source.write_text(model)
    return patched_source


def chip_top_runner():
    proj_path = Path(__file__).resolve().parent
    build_dir = Path("sim_build")
    libs_ref = Path(pdk_root) / pdk / "libs.ref"

    sources = []
    defines = {f"SLOT_{slot.upper()}": True, "CHIP_SIM": True}
    includes = [proj_path / "../src/"]
    src_path = proj_path / "../src/"

    # Set the LibreLane PDK/SCL/PAD defines
    defines[f"PDK_{pdk.replace('-','_')}"] = True
    defines[f"SCL_{scl}"] = True
    defines[f"PAD_{pad}"] = True
    defines[f"SRAM_{sram}"] = True

    sources.append(libs_ref / scl / "verilog" / f"{scl}.v")

    if gl:
        # We use the powered netlist
        sources.append(proj_path / f"../final/pnl/chip_top.pnl.v")

        defines.update({"FUNCTIONAL": True, "USE_POWER_PINS": True})
    else:
        sources.append(src_path / "chip_top.sv")
        sources.append(src_path / "chip_core.sv")
        sources.append(src_path / "femto-bio/femto_bio_core.v")
        sources.append(src_path / "femto-bio/femto_bio.v")
        sources.append(src_path / "femto-bio/femto_quark_bi.v")
        sources.append(src_path / "femto-bio/femto_ram_mux.v")
        sources.append(src_path / "femto-bio/femto_ram.v")
        sources.append(src_path / "femto-bio/femto_reg_file.v")
        sources.append(src_path / "femto-bio/pio_divider.v")
        sources.append(src_path / "femto-bio/regfifo.v")
        sources.append(src_path / "tinyQV/cpu/tinyqv.v")
        sources.append(src_path / "tinyQV/cpu/alu.v")
        sources.append(src_path / "tinyQV/cpu/buffer.v")
        sources.append(src_path / "tinyQV/cpu/core.v")
        sources.append(src_path / "tinyQV/cpu/counter.v")
        sources.append(src_path / "tinyQV/cpu/cpu.v")
        sources.append(src_path / "tinyQV/cpu/decode.v")
        sources.append(src_path / "tinyQV/cpu/mem_ctrl.v")
        sources.append(src_path / "tinyQV/cpu/qspi_ctrl.v")
        sources.append(src_path / "tinyQV/cpu/qspi_setup.v")
        sources.append(src_path / "tinyQV/cpu/register.v")
        sources.append(src_path / "tinyQV/cpu/latch_reg.v")
        sources.append(src_path / "tinyQV/cpu/time.v")
        sources.append(src_path / "tinyQV/cpu/internal_ram.v")
        sources.append(src_path / "tinyQV/peri/uart/uart_tx.v")
        sources.append(src_path / "project.v")
        sources.append(src_path / "peripherals.v")
        sources.append(src_path / "peri_byte_empty.v")
        sources.append(src_path / "peri_full_empty.v")
        sources.append(src_path / "user_peripherals/uart/peri_uart.v")
        sources.append(src_path / "user_peripherals/uart/uart_rx.v")
        sources.append(src_path / "user_peripherals/uart/uart_tx.v")
        sources.append(src_path / "user_peripherals/spi.v")
        sources.append(src_path / "user_peripherals/game_pmod.v")
        sources.append(src_path / "user_peripherals/matt_pwm/matt_pwm.v")
        sources.append(src_path / "user_peripherals/matt_pwm/pwm_strobe_gen.v")
        sources.append(src_path / "user_peripherals/matt_pwm/pwm.v")
        sources.append(src_path / "user_peripherals/usbcdc/peripheral.v")
        sources.append(src_path / "user_peripherals/usbcdc/bulk_endp.v")
        sources.append(src_path / "user_peripherals/usbcdc/ctrl_endp.v")
        sources.append(src_path / "user_peripherals/usbcdc/in_fifo.v")
        sources.append(src_path / "user_peripherals/usbcdc/out_fifo.v")
        sources.append(src_path / "user_peripherals/usbcdc/phy_rx.v")
        sources.append(src_path / "user_peripherals/usbcdc/phy_tx.v")
        sources.append(src_path / "user_peripherals/usbcdc/sie.v")
        sources.append(src_path / "user_peripherals/usbcdc/usb_cdc.v")
        sources.append(src_path / "user_peripherals/vga_gfx/peripheral.v")
        sources.append(src_path / "user_peripherals/vga_gfx/vga_timing.v")
        sources.append(src_path / "user_peripherals/vga_gfx/latch_config.v")
        sources.append(src_path / "user_peripherals/pwl_synth/pwl_synth.sv")
        sources.append(src_path / "user_peripherals/pwl_synth/pwl_synth_memory.sv")
        sources.append(src_path / "user_peripherals/pulse_transmitter/peripheral.v")
        sources.append(src_path / "user_peripherals/pulse_transmitter/carrier.v")
        sources.append(src_path / "user_peripherals/pulse_transmitter/countdown_timer.v")
        sources.append(src_path / "user_peripherals/pulse_transmitter/delay_1.v")
        sources.append(src_path / "user_peripherals/pulse_transmitter/delay_2.v")
        sources.append(src_path / "user_peripherals/pulse_transmitter/simple_falling_edge_detector.v")
        sources.append(src_path / "user_peripherals/pulse_transmitter/simple_rising_edge_detector.v")        
        sources.append(src_path / "user_peripherals/ubcd/ascii.v")
        sources.append(src_path / "user_peripherals/ubcd/cistercian.v")
        sources.append(src_path / "user_peripherals/ubcd/kaktovik.v")
        sources.append(src_path / "user_peripherals/ubcd/peripheral.v")
        sources.append(src_path / "user_peripherals/ubcd/ubcd.v")

        includes.append(src_path / "user_peripherals/pwl_synth/")

    sources.append(libs_ref / pad / "verilog" / f"{pad}.v")

    for depth in (256, 512, 1024):
        sram_model = libs_ref / sram / "verilog" / f"{sram}__sram{depth}x8m8wm1.v"
        if gl and sram == "gf180mcu_ocd_ip_sram":
            # Sample the operation, address and masked write data together.
            # The model still performs the access on the delayed clock edge.
            sram_model = patch_model(
                sram_model,
                build_dir,
                (
                    r"^always @\(CLK\) write_flag_dly = #200 write_flag;\n"
                    r"always @\(CLK\) read_flag_dly  = #200 read_flag;\n\n"
                    r"always @\(posedge CLK\) marked_a = A;",
                    "reg [7:0] write_data_at_edge;\n"
                    "always @(posedge CLK) begin\n"
                    "  write_flag_dly = write_flag;\n"
                    "  read_flag_dly = read_flag;\n"
                    "  marked_a = A;\n"
                    "  write_data_at_edge = cd5;\n"
                    "end",
                ),
                (r"^  if \(write_flag\) begin", "  if (write_flag_dly) begin"),
                (r"^  else if \(read_flag\) begin", "  else if (read_flag_dly) begin"),
                (r"mem\[A\] = cd5;", "mem[marked_a] = write_data_at_edge;"),
            )
        sources.append(sram_model)

    sources += [
        # Custom IP
        proj_path / "../ip/gf180mcu_ws_ip__logo/vh/gf180mcu_ws_ip__logo.v",
        proj_path / "../ip/gf180mcu_ws_ip__marker/vh/gf180mcu_ws_ip__marker.v",
        proj_path / "../ip/gf180mcu_ws_ip__qrcode_id/vh/gf180mcu_ws_ip__qrcode_id.v",
        proj_path / "../ip/gf180mcu_ws_ip__shuttle_id/vh/gf180mcu_ws_ip__shuttle_id.v",
        proj_path / "../ip/gf180mcu_ws_ip__project_id/vh/gf180mcu_ws_ip__project_id.v",

        proj_path / "../ip/gf180mcu_tnt_io/gf180mcu_tnt_io__bi_24t_usb.v",
        
        # Testbench
        "tb_top.v"
    ]

    build_args = []

    if sim == "icarus":
        # For debugging
        # build_args = ["-Winfloop", "-pfileline=1"]
        build_args += ["-gno-strict-declaration"]

    if sim == "verilator":
        build_args = ["--timing", "--trace", "--trace-fst", "--trace-structs"]

    runner = get_runner(sim)
    runner.build(
        sources=sources,
        build_dir=build_dir,
        hdl_toplevel=hdl_toplevel,
        defines=defines,
        always=True,
        includes=includes,
        build_args=build_args,
        waves=True,
    )

    plusargs = []

    runner.test(
        hdl_toplevel=hdl_toplevel,
        test_module=os.getenv("COCOTB_TEST_MODULES", "test_chip_top,user_peripherals.gpio"),
        plusargs=plusargs,
        waves=True,
    )


if __name__ == "__main__":
    chip_top_runner()
