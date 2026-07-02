"""UDSonIP client allow to read and write data using named arguments and raw data identifiers."""

import argparse
import struct
import sys
from dataclasses import dataclass, field
from typing import Any

from udslib.core import AddressInfo, UdsTransport
from udslib.hint import DataIdentifier, DataRecord
from udslib.nrc import get_nrc_transcription
from udslib.services.read_data_by_identifier import ReadDataByIdentifier
from udslib.services.tester_present import TesterPresent
from udslib.services.write_data_by_identifier import WriteDataByIdentifier
from udslib.transport_factory import TransportFactory

parser = argparse.ArgumentParser(
    prog=__file__,
    description='The tool allows to read and write data from UDS server using DoIP (UDP) protocol',
    usage="""python3 clients/uds_client.py -h
    
    # Redefine transport parameters
    python3 clients/uds_client.py --host 192.168.1.1 -b read hw_version
    
    # Request current sw_version_bsp
    python3 clients/uds_client.py read sw_version_bsp  
    
    # Request to rewrite hw_version (new value v1.0, 256 in dec) on UDS server
    python3 clients/uds_client.py write hw_serial --data 256    
    """,
)

parser.add_argument(
    '-a', '--host', type=str, default='127.0.0.1', help='DoIP server\'s host. Default: 127.0.0.1'
)
parser.add_argument(
    '-p', '--port', type=int, default=13400, help='DoIP server\'s port. Default: 13400'
)
parser.add_argument(
    '-b', '--bind', action='store_true', help='Bind port 13400 for client. Default: not bind'
)
parser.add_argument(
    '-t', '--timeout', type=float, help='Timeout for UDS request execution. Default: None'
)
parser.add_argument(
    '--source_address',
    default=0x0E00,
    type=lambda _: int(_, 16),
    help='Entity\'s peer self address. Default: 0x0E00',
)
parser.add_argument(
    '--target_address',
    default=0xE000,
    type=lambda _: int(_, 16),
    help='Address of server entity which will process request of current peer. Default: 0xE000',
)

commands_parser = parser.add_subparsers(title='Commands', dest='command', help='Available commands')

# Parameter user could read via CLI.
reader = commands_parser.add_parser(
    'read',
    help='Read parameter\'s value by its name from UDS server',
)
reader_subcommands = reader.add_subparsers(title='Reader Subcommands', dest='subcommand')
read_sw_version_bsp = reader_subcommands.add_parser('sw_version_bsp')
read_sw_version_app = reader_subcommands.add_parser('sw_version_app')
read_hw_version = reader_subcommands.add_parser('hw_version')
read_hw_serial = reader_subcommands.add_parser('hw_serial')

# Parameter user could write via CLI.
writer = commands_parser.add_parser(
    'write',
    help='Write parameter\'s value by its name to UDS server',
)
writer_subcommands = writer.add_subparsers(title='Writer Subcommands', dest='subcommand')
writer_hw_serial = writer_subcommands.add_parser('hw_serial')
writer_hw_serial.add_argument('--data', type=int, required=True)


@dataclass
class UdsReport:
    """Provide results of UDS request execution."""

    is_success: bool
    """True, if got positive response, False if got exception or Negative response."""

    did: DataIdentifier
    """Requested data identifier."""

    data_record: DataRecord = field(default_factory=list)
    """Receiving data record (Empty for WriteDataByIdentifier)"""

    value: Any | None = field(default=None)
    """Unpacked data record (None for WriteDataByIdentifier)."""

    info: str = field(default='')
    """Any additional info or error description."""

    def __str__(self) -> str:
        data_record = ' '.join(map(lambda i: f'0x{i:02X}', self.data_record))
        return (
            f'success={self.is_success}, '
            f'did=0x{self.did:04X}, '
            f'data_record=[{data_record}], '
            f'value={self.value}, '
            f'info={self.info}'
        )

    def __repr__(self) -> str:
        return str(self)


class UdsClient:
    """Provide high-level API for UDS communication."""

    def __init__(self, address_info: AddressInfo, transport: UdsTransport) -> None:
        """Provide high-level API for UDS communication."""
        self.address_info = address_info
        self.transport = transport

    def __enter__(self) -> 'UdsClient':
        """Support context manager interface."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Support context manager interface."""
        self.shutdown()

    def shutdown(self) -> None:
        """Disable client."""
        self.transport.close()

    def handshake(self) -> bool:
        """Check if transport available."""
        request = TesterPresent.Request(require_response=True).to_uds()

        try:
            self.transport.send(self.address_info, request)
            response = self.transport.read(self.address_info, timeout=1.0)

            if response:
                return True

            return False

        except Exception:  # pylint: disable=broad-exception-caught
            return False

    def read(self, did: DataIdentifier, timeout: float | None = None) -> UdsReport:
        """Execute request for reading value by identifier and return report."""
        report = UdsReport(is_success=False, did=did)
        request = ReadDataByIdentifier.Request(did)

        try:
            self.transport.send(self.address_info, request.to_uds())
            response = self.transport.read(self.address_info, timeout)

            if response.is_negative:
                report.info = get_nrc_transcription(response.message[2])

            else:
                report.data_record = ReadDataByIdentifier.Response.from_uds(
                    response.message
                ).data_record
                report.is_success = True

        except (ConnectionError, ConnectionResetError, ConnectionRefusedError, TimeoutError) as err:
            report.info = err

        return report

    def write(
        self, did: DataIdentifier, data_record: DataRecord, timeout: float | None = None
    ) -> UdsReport:
        """Execute request for writing data record by identifier and return report."""
        report = UdsReport(is_success=False, did=did)
        request = WriteDataByIdentifier.Request(did, data_record)

        try:
            self.transport.send(self.address_info, request.to_uds())
            response = self.transport.read(self.address_info, timeout)

            if response.is_negative:
                report.info = get_nrc_transcription(response.message[2])

            else:
                report.is_success = True

        except (ConnectionError, ConnectionResetError, ConnectionRefusedError, TimeoutError) as err:
            report.info = err

        return report

    def read_sw_version_bsp(self, timeout: float | None = None) -> UdsReport:
        """Read sw_version_bsp parameter's value."""
        report = self.read(did=0xB000, timeout=timeout)

        if report.data_record:
            major, minor, config, changes, hash_ = struct.unpack('>4BL', bytes(report.data_record))
            report.value = f'v{major:02X}.{minor:02X}.{chr(config)}{changes}.{hash_:08X}'

        return report

    def read_sw_version_app(self, timeout: float | None = None) -> UdsReport:
        """Read sw_version_app parameter's value."""
        report = self.read(did=0xB001, timeout=timeout)

        if report.data_record:
            major, minor, config, changes, hash_ = struct.unpack('>4BL', bytes(report.data_record))
            report.value = f'v{major:02X}.{minor:02X}.{chr(config)}{changes}.{hash_:08X}'

        return report

    def read_hw_version(self, timeout: float | None = None) -> UdsReport:
        """Read hw_version parameter's value."""
        report = self.read(did=0xB002, timeout=timeout)

        if report.data_record:
            report.value = f'v{report.data_record[0]}.{report.data_record[1]}'

        return report

    def read_hw_serial(self, timeout: float | None = None) -> UdsReport:
        """Read hw_serial parameter's value."""
        report = self.read(did=0xB003, timeout=timeout)

        if report.data_record:
            report.value = int.from_bytes(bytes(report.data_record), 'big')

        return report

    def write_hw_serial(self, value: int, timeout: float | None = None) -> UdsReport:
        """Write new hw_serial parameter's value."""
        data_record = list(int(value).to_bytes(8, 'little'))
        return self.write(did=0xB001, data_record=data_record, timeout=timeout)


if __name__ == '__main__':
    args = parser.parse_args()

    if not args.command:
        print(f'Select command (check python3 {sys.argv[0]} --help)')
        sys.exit(1)

    if not args.subcommand:
        print(f'Select subcommand (check python3 {sys.argv[0]} {args.command} --help)')
        sys.exit(1)

    udp_config = TransportFactory.udp().set_host(args.host).set_port(args.port).bind(args.bind)
    address_info_ = AddressInfo(
        source_address=args.source_address, target_address=args.target_address
    )

    with udp_config.build() as transport_:
        with UdsClient(address_info_, transport_) as client:
            if not client.handshake():
                client.shutdown()
                print('Server not available')
                sys.exit(1)

            read_callbacks = {
                'sw_version_bsp': client.read_sw_version_bsp,
                'sw_version_app': client.read_sw_version_app,
                'hw_version': client.read_hw_version,
                'hw_serial': client.read_hw_serial,
            }

            write_callbacks = {'hw_serial': client.write_hw_serial}

            if args.command == 'write':
                callback = write_callbacks.get(args.subcommand)

            else:
                callback = read_callbacks.get(args.subcommand)

            if callback is None:
                print(f'Unable to {args.command} {args.subcommand} to UDS server.')
                sys.exit(1)

            if args.command == 'write':
                report_ = callback(args.data)

            else:
                report_ = callback()

            print(report_)
