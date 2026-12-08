# SPDX-License-Identifier: Apache-2.0

"""Exercise USB CDC through the chip's USB pads and TinyQV MMIO."""

from struct import pack

import cocotb
from cocotb.triggers import First, RisingEdge, Timer, with_timeout

from tqv import TinyQV

PERIPHERAL_NUM = 7
DATA_REG = 0x00
STATUS_REG = 0x04
PRODUCT_ID_REG = 0x10
DEFAULT_PRODUCT_ID = 0x0003
TX_BUSY = 1 << 0
RX_READY = 1 << 1
CONFIGURED = 1 << 2

BIT_TIME_PS = 83_333
SE0, K, J = 0b00, 0b01, 0b10
OUT, IN, SETUP = 0xE1, 0x69, 0x2D
DATA0, DATA1 = 0xC3, 0x4B
ACK, NAK = 0xD2, 0x5A
SET_ADDRESS, GET_DESCRIPTOR, SET_CONFIGURATION = 5, 6, 9
CTRL_ENDPOINT, BULK_ENDPOINT = 0, 1
MAX_PACKET_SIZE = 8
DEVICE_ADDRESS = 5


def usb_crc(value, bit_count, crc, polynomial):
    """Compute a USB CRC over bits in wire order, least significant first."""
    for _ in range(bit_count):
        feedback = (crc ^ value) & 1
        crc >>= 1
        if feedback:
            crc ^= polynomial
        value >>= 1
    return crc


def data_crc(payload):
    crc = usb_crc(int.from_bytes(payload, "little"), 8 * len(payload), 0xFFFF, 0xA001)
    return (crc ^ 0xFFFF).to_bytes(2, "little")


class UsbHost:
    def __init__(self, dut):
        self.dut = dut

    async def wait_for_attach(self):
        assert int(self.dut.usb_bus.value) == SE0
        await with_timeout(RisingEdge(self.dut.usb_dp), 20, "ms")
        await Timer(100, "us")

    async def reset_bus(self):
        # Hold SE0 past the PHY reset threshold.
        assert int(self.dut.usb_bus.value) == J
        self.dut.usb_host_drive.value = SE0
        await Timer(10, "us")
        self.dut.usb_host_drive.value = "ZZ"
        await Timer(2, "us")
        assert int(self.dut.usb_bus.value) == J

    async def send(self, packet):
        await Timer(2 * BIT_TIME_PS, "ps")
        state = J
        ones = 0
        for byte in bytes([0x80]) + packet:  # SYNC precedes the packet PID.
            for bit_index in range(8):
                if byte & (1 << bit_index):
                    ones += 1
                else:
                    state ^= J | K
                    ones = 0
                self.dut.usb_host_drive.value = state
                await Timer(BIT_TIME_PS, "ps")
                if ones == 6:
                    state ^= J | K
                    ones = 0
                    self.dut.usb_host_drive.value = state
                    await Timer(BIT_TIME_PS, "ps")
        self.dut.usb_host_drive.value = SE0
        await Timer(2 * BIT_TIME_PS, "ps")
        self.dut.usb_host_drive.value = J
        await Timer(BIT_TIME_PS, "ps")
        self.dut.usb_host_drive.value = "ZZ"

    async def receive(self):
        await with_timeout(RisingEdge(self.dut.usb_dn), 16 * BIT_TIME_PS, "ps")
        await Timer(BIT_TIME_PS // 2, "ps")
        previous = J
        ones = 0
        bits = []
        # SYNC, PID, up to eight payload bytes, CRC, and bit stuffing fit in 128 bits.
        for _ in range(128):
            state = int(self.dut.usb_bus.value)
            if state == SE0:
                assert len(bits) >= 16 and len(bits) % 8 == 0, "Incomplete USB packet"
                assert ones < 6, "Missing stuffed bit before EOP"
                await Timer(BIT_TIME_PS, "ps")
                assert int(self.dut.usb_bus.value) == SE0, "Missing second SE0 bit"
                await Timer(BIT_TIME_PS, "ps")
                assert int(self.dut.usb_bus.value) == J, "Missing J after EOP"
                packet = bytes(
                    sum(bit << index for index, bit in enumerate(bits[start:start + 8]))
                    for start in range(0, len(bits), 8)
                )
                assert packet[0] == 0x80, f"Invalid USB SYNC in {packet.hex(' ')}"
                return packet[1:]

            assert state in (J, K), "Invalid differential USB state"
            bit = int(state == previous)
            if ones == 6:
                assert bit == 0, "Missing stuffed bit"
            else:
                bits.append(bit)
            ones = ones + 1 if bit else 0
            previous = state
            await Timer(BIT_TIME_PS, "ps")
        raise AssertionError("USB packet did not end within 128 bits")

    async def expect_handshake(self, pid):
        packet = await self.receive()
        assert packet == bytes([pid]), f"Expected PID 0x{pid:02x}, got {packet.hex(' ')}"

    async def expect_no_response(self):
        response = RisingEdge(self.dut.usb_dn)
        assert await First(response, Timer(16 * BIT_TIME_PS, "ps")) is not response, (
            "Device unexpectedly responded"
        )

    async def acknowledge(self):
        await self.send(bytes([ACK]))
        # Allow the SIE to report the completed transaction to the endpoint.
        await Timer(1, "us")

    async def token(self, pid, address, endpoint):
        value = address | (endpoint << 7)
        crc = usb_crc(value, 11, 0x1F, 0x14) ^ 0x1F
        await self.send(bytes([pid]) + (value | (crc << 11)).to_bytes(2, "little"))

    async def send_data(self, pid, payload):
        await self.send(bytes([pid]) + payload + data_crc(payload))

    async def write_data(self, address, endpoint, pid, payload):
        await self.token(OUT, address, endpoint)
        await self.send_data(pid, payload)
        await self.expect_handshake(ACK)

    async def read_data(self, address, endpoint, pid):
        await self.token(IN, address, endpoint)
        packet = await self.receive()
        assert packet[0] == pid, f"Expected PID 0x{pid:02x}, got {packet.hex(' ')}"
        payload = packet[1:-2]
        assert packet[-2:] == data_crc(payload), f"Invalid data CRC in {packet.hex(' ')}"
        return payload

    async def setup(self, address, request_type, request, value, length=0):
        await self.token(SETUP, address, CTRL_ENDPOINT)
        await self.send_data(DATA0, pack("<BBHHH", request_type, request, value, 0, length))
        await self.expect_handshake(ACK)

    async def get_descriptor(self, address, descriptor_type, length, *, retry_packets=False):
        await self.setup(address, 0x80, GET_DESCRIPTOR, descriptor_type << 8, length)
        descriptor = bytearray()
        pid = DATA1
        while len(descriptor) < length:
            payload = await self.read_data(address, CTRL_ENDPOINT, pid)
            assert len(payload) == min(length - len(descriptor), MAX_PACKET_SIZE)
            if retry_packets:
                replay = await self.read_data(address, CTRL_ENDPOINT, pid)
                assert replay == payload, f"Control IN retry changed data at offset {len(descriptor)}"
            descriptor.extend(payload)
            await self.acknowledge()
            pid ^= DATA0 ^ DATA1
        await self.write_data(address, CTRL_ENDPOINT, DATA1, b"")
        return descriptor

    async def control_write(self, address, request, value):
        await self.setup(address, 0, request, value)
        assert await self.read_data(address, CTRL_ENDPOINT, DATA1) == b""
        await self.acknowledge()


@cocotb.test()
async def test_power_on(dut):
    """Check the reset state and product ID register before USB attachment."""
    tqv = TinyQV(dut, PERIPHERAL_NUM)
    host = UsbHost(dut)
    await tqv.reset(gpio_outputs=0)
    assert await tqv.read_reg(STATUS_REG) == 0
    assert await tqv.read_word_reg(PRODUCT_ID_REG) == DEFAULT_PRODUCT_ID
    assert not await tqv.is_interrupt_asserted()
    assert int(dut.usb_bus.value) == SE0
    await host.token(IN, 0, CTRL_ENDPOINT)
    await host.expect_no_response()

    await tqv.write_word_reg(PRODUCT_ID_REG, 0x12345156)
    assert await tqv.read_word_reg(PRODUCT_ID_REG) == 0x5156
    await tqv.write_reg(PRODUCT_ID_REG, 0xFF)
    assert await tqv.read_word_reg(PRODUCT_ID_REG) == 0x5156

    await tqv.reset(gpio_outputs=0)
    assert await tqv.read_word_reg(PRODUCT_ID_REG) == DEFAULT_PRODUCT_ID


@cocotb.test()
async def test_enumeration_and_bulk_transfer(dut):
    """Enumerate the device and transfer data between the USB pads and CPU."""
    tqv = TinyQV(dut, PERIPHERAL_NUM)
    host = UsbHost(dut)
    await tqv.reset(gpio_outputs=0)

    # Firmware sets the product ID once at boot, before the host resets the bus.
    product_id = 0x5156  # "QV"
    await tqv.write_hword_reg(PRODUCT_ID_REG, product_id)
    assert await tqv.read_word_reg(PRODUCT_ID_REG) == product_id
    await host.wait_for_attach()
    await host.reset_bus()
    assert await tqv.read_word_reg(PRODUCT_ID_REG) == product_id

    # Withhold the ACK from the first transmission of each packet, including
    # the final short packet. After the retry is acknowledged, the transfer advances.
    expected_device = bytes([
        18, 1, 0, 2, 2, 0, 0, MAX_PACKET_SIZE,
        0x09, 0x12, *product_id.to_bytes(2, "little"),  # idVendor and idProduct
        0, 1, 0, 0, 0, 1,  # bcdDevice, string indices, bNumConfigurations
    ])
    device = await host.get_descriptor(0, 1, len(expected_device), retry_packets=True)
    assert device == expected_device

    await host.control_write(0, SET_ADDRESS, DEVICE_ADDRESS)

    config = await host.get_descriptor(DEVICE_ADDRESS, 2, 67)
    assert config[:6] == bytes([9, 2, 67, 0, 2, 1])
    assert config[-14:] == bytes([
        7, 5, BULK_ENDPOINT, 2, MAX_PACKET_SIZE, 0, 0,
        7, 5, 0x80 | BULK_ENDPOINT, 2, MAX_PACKET_SIZE, 0, 0,
    ])
    assert await tqv.read_reg(STATUS_REG) == 0

    await host.control_write(DEVICE_ADDRESS, SET_CONFIGURATION, 1)
    assert await tqv.read_reg(STATUS_REG) == CONFIGURED

    await host.token(IN, DEVICE_ADDRESS, BULK_ENDPOINT)
    await host.expect_handshake(NAK)

    tx_data = bytes([0xFF, 0xFF, 0x00, 0x81, 0x7E, 0x42, 0xA5, 0x19])
    for byte in tx_data:
        await tqv.write_reg(DATA_REG, byte)
    assert await tqv.read_reg(STATUS_REG) == CONFIGURED | TX_BUSY

    # The host retries an unacknowledged IN transaction with the same data toggle.
    assert await host.read_data(DEVICE_ADDRESS, BULK_ENDPOINT, DATA0) == tx_data
    assert await tqv.read_reg(STATUS_REG) == CONFIGURED | TX_BUSY
    assert await host.read_data(DEVICE_ADDRESS, BULK_ENDPOINT, DATA0) == tx_data
    await host.acknowledge()
    assert await tqv.read_reg(STATUS_REG) == CONFIGURED

    # A zero-length packet terminates the transfer after the full-size packet.
    assert await host.read_data(DEVICE_ADDRESS, BULK_ENDPOINT, DATA1) == b""
    await host.acknowledge()
    await host.token(IN, DEVICE_ADDRESS, BULK_ENDPOINT)
    await host.expect_handshake(NAK)

    rx_data = bytes([0x24, 0xFF, 0xFF, 0x00])
    await host.token(OUT, DEVICE_ADDRESS, BULK_ENDPOINT)
    bad_crc = (int.from_bytes(data_crc(rx_data), "little") ^ 1).to_bytes(2, "little")
    await host.send(bytes([DATA0]) + rx_data + bad_crc)
    await host.expect_no_response()
    assert await tqv.read_reg(STATUS_REG) == CONFIGURED
    assert not await tqv.is_interrupt_asserted()

    await host.write_data(DEVICE_ADDRESS, BULK_ENDPOINT, DATA0, rx_data)
    for byte in rx_data:
        assert await tqv.read_reg(STATUS_REG) == CONFIGURED | RX_READY
        assert await tqv.is_interrupt_asserted()
        assert await tqv.read_reg(DATA_REG) == byte
    assert await tqv.read_reg(STATUS_REG) == CONFIGURED
    assert not await tqv.is_interrupt_asserted()

    # Leave one byte in the MMIO buffer and another in the USB FIFO across reset.
    await host.write_data(DEVICE_ADDRESS, BULK_ENDPOINT, DATA1, b"\xa6\x5c")
    assert await tqv.read_reg(STATUS_REG) & RX_READY
    assert await tqv.is_interrupt_asserted()
    await host.reset_bus()
    assert not await tqv.read_reg(STATUS_REG) & RX_READY, "USB reset left RX_READY set"
    assert not await tqv.is_interrupt_asserted()
    assert await tqv.read_word_reg(PRODUCT_ID_REG) == product_id
    assert await host.get_descriptor(0, 1, len(expected_device)) == expected_device

    await host.control_write(0, SET_ADDRESS, DEVICE_ADDRESS)
    await host.control_write(DEVICE_ADDRESS, SET_CONFIGURATION, 1)
    assert await tqv.read_reg(STATUS_REG) == CONFIGURED
    await host.write_data(DEVICE_ADDRESS, BULK_ENDPOINT, DATA0, b"\x91")
    assert await tqv.read_reg(STATUS_REG) == CONFIGURED | RX_READY
    assert await tqv.is_interrupt_asserted()
    assert await tqv.read_reg(DATA_REG) == 0x91
    assert await tqv.read_reg(STATUS_REG) == CONFIGURED
    assert not await tqv.is_interrupt_asserted()
