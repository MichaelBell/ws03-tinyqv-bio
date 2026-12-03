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


def patch_model(source, build_dir, pattern, replacement):
    model, count = re.subn(pattern, replacement, source.read_text(), flags=re.MULTILINE)
    if count != 1:
        raise ValueError(f"Expected one match for the gate-level model patch in {source}")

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

    cell_library = libs_ref / scl / "verilog" / f"{scl}.v"
    if gl and scl == "gf180mcu_as_sc_mcu7t3v3":
        # The OCD SRAM model checks live GWEN 100 ps after the rising clock edge.
        cell_library = patch_model(
            cell_library,
            build_dir,
            r"(^module gf180mcu_as_sc_mcu7t3v3__dlybuff_2\s*\([^;]*;\s*)assign Y = A;",
            r"\1timeunit 1ps / 1ps;\nassign #200 Y = A;",
        )
    sources.append(cell_library)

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

    sources.append(libs_ref / pad / "verilog" / f"{pad}.v")

    for depth in (256, 512, 1024):
        sram_model = libs_ref / sram / "verilog" / f"{sram}__sram{depth}x8m8wm1.v"
        if gl and sram == "gf180mcu_ocd_ip_sram":
            # Zero-delay logic can change A and D before the delayed write.
            # Use their rising-edge values, as the model already does for read addresses.
            sram_model = patch_model(
                sram_model,
                build_dir,
                r"(^always @\(posedge CLK\) marked_a = A;[\s\S]*?)mem\[A\] = cd5;",
                r"reg [7:0] write_data_at_edge;\nalways @(posedge CLK) write_data_at_edge = cd5;\n"
                r"\1mem[marked_a] = write_data_at_edge;",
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
