"""Start the console on a configured host interface, failing closed if absent."""
import fcntl
import json
import os
from pathlib import Path
import socket
import struct
import sys


def interface_address(name):
    if not isinstance(name, str) or not name or len(name.encode()) > 15:
        raise ValueError('Invalid network interface name')
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        result = fcntl.ioctl(sock.fileno(), 0x8915, struct.pack('256s', name.encode()))
    return socket.inet_ntoa(result[20:24])


def main():
    config = json.loads(Path('/app/config.json').read_text())
    host = interface_address(config['bind_interface']) if config.get('bind_interface') else config.get('bind_host', '127.0.0.1')
    env = os.environ.copy()
    env['THERMAL_TOKEN'] = Path('/app/access-token').read_text().strip()
    os.execve(sys.executable, [sys.executable, '-u', '/app/thermal.py',
                              '--config', '/app/config.json', '--host', host,
                              '--port', str(config.get('bind_port', 8110))], env)


if __name__ == '__main__':
    main()
