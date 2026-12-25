#!/usr/bin/env python3
"""Deploy the console inventory to the existing TrueNAS app with rollback."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import urllib.request

ROOT = Path('/mnt/apps-nvme/thermal-console')
FILES = ('fan_inventory.py', 'thermal.py', 'web/hardware.js', 'container_entry.py')
APP = 'nas-thermal-console'


def call(method, *args, job=False):
    result = subprocess.run(['midclt', 'call', *(['-j'] if job else []), method,
                             *map(json.dumps, args)], capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise RuntimeError(method + ': ' + result.stderr[-500:])
    return json.loads(result.stdout) if result.stdout.strip() else None


def replace(path, data):
    temporary = path.with_name(path.name + '.inventory-new')
    try:
        temporary.write_bytes(data)
        temporary.chmod(path.stat().st_mode & 0o777 if path.exists() else 0o644)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--interface', default='eno1', help='Interface used for verification')
    args = parser.parse_args()
    source = args.source.resolve()
    if not (Path('/sys/class/net') / args.interface / 'address').is_file() or '/' in args.interface:
        raise SystemExit('Invalid interface')
    if call('app.query', [['name', '=', APP]])[0]['state'] != 'RUNNING':
        raise SystemExit('Expected running thermal app')
    for name in FILES:
        data = (source / name).read_bytes()
        if name.endswith('.py'):
            compile(data, name, 'exec')
    config_path = ROOT / 'config.json'
    config = json.loads(config_path.read_text())
    mappings = config.setdefault('fan_inventory', [])
    if any(x.get('header') == 'FAN1' for x in mappings):
        raise SystemExit('FAN1 already configured; review existing mapping')
    config.pop('bind_interface', None)
    config.update(bind_host='0.0.0.0', bind_port=8110)
    mappings.append(dict(header='FAN1', physical_header=None, fan='Noctua',
                         connector_pins=None, connection_status='Reported by operator',
                         sensor_id=None, sensor_verified=False,
                         cooling_zone='Drive 4 and Drive 5 are cooler; fan association unknown',
                         zone_status='Unverified'))
    backup = ROOT / ('.fan-inventory-backup-' + time.strftime('%Y%m%d-%H%M%S'))
    backup.mkdir(mode=0o700)
    originals = {}
    for name in (*FILES, 'config.json'):
        path = ROOT / name
        originals[name] = path.read_bytes() if path.exists() else None
        if originals[name] is not None:
            target = backup / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    stopped = False
    try:
        for name in FILES:
            replace(ROOT / name, (source / name).read_bytes())
        replace(config_path, (json.dumps(config, indent=2) + '\n').encode())
        call('app.stop', APP, job=True)
        stopped = True
        call('app.start', APP, job=True)
        address = subprocess.check_output(['ip', '-4', '-o', 'addr', 'show', 'dev', args.interface], text=True).split()[3].split('/')[0]
        token = (ROOT / 'access-token').read_text().strip()
        for attempt in range(20):
            try:
                request = urllib.request.Request('http://' + address + ':8110/api/hardware',
                                                 headers={'Authorization': 'Bearer ' + token})
                with urllib.request.urlopen(request, timeout=5) as response:
                    data = json.load(response)
                if any(x.get('header') == 'FAN1' for x in data['fan_inventory']):
                    print('Verified FAN1 inventory at http://' + address + ':8110/; backup ' + str(backup))
                    return
            except (OSError, ValueError, KeyError):
                pass
            time.sleep(2)
        raise RuntimeError('Console verification failed')
    except Exception:
        if stopped:
            try:
                call('app.stop', APP, job=True)
            except RuntimeError:
                pass
        for name, data in originals.items():
            path = ROOT / name
            if data is None:
                path.unlink(missing_ok=True)
            else:
                replace(path, data)
        if stopped:
            call('app.start', APP, job=True)
        raise


if __name__ == '__main__':
    main()
