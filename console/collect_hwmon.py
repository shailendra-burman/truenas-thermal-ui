"""Read existing Linux hwmon and udev metadata. Run via SSH stdin."""
import json
from pathlib import Path
import time


def number(path, scale=1):
    try:
        return float(path.read_text().strip()) / scale
    except (OSError, ValueError):
        return None


def identity(real):
    for block in Path('/sys/class/block').glob('*'):
        try:
            if (block/'partition').exists() or (block/'device').resolve(strict=True) != real.parent.parent:
                continue
            props = {}
            try:
                data = Path('/run/udev/data')/('b'+(block/'dev').read_text().strip())
                for line in data.read_text().splitlines():
                    if line.startswith('E:') and '=' in line:
                        key, value = line[2:].split('=', 1)
                        props[key] = value
            except OSError:
                pass
            kind = 'hdd' if (block/'queue/rotational').read_text().strip() == '1' else 'ssd'
            return block.name, props.get('ID_SERIAL_SHORT'), kind
        except OSError:
            continue
    return None, None, 'hdd'


def collect():
    sensors, fans = [], []
    now = time.monotonic()
    for d in sorted(Path('/sys/class/hwmon').glob('hwmon*')):
        try:
            name = (d/'name').read_text().strip()
            real = d.resolve(strict=True)
            prefix = str(real.parent.parent) if real.parent.name == 'hwmon' else str(real)
            block, serial, kind = identity(real) if name == 'drivetemp' else (None, None, 'ssd' if name == 'nvme' else 'motherboard')
            for p in sorted(d.glob('temp*_input')):
                label = p.with_name(p.name.replace('_input', '_label'))
                try:
                    title = label.read_text().strip()
                except OSError:
                    title = p.name.replace('_input', '')
                sensors.append(dict(id=prefix+'/'+p.name, label=(block+' · '+serial if block and serial else block) or name+' · '+title,
                                    serial=serial, kind=kind, value=number(p, 1000), sample_at=now,
                                    state='Unverified auxiliary input' if title.startswith('AUXTIN') else 'Sensor reading'))
            for p in sorted(d.glob('fan*_input')):
                channel = p.name.replace('_input', '')
                pwm = 'pwm'+channel[3:]
                duty = number(d/pwm)
                fans.append(dict(id=prefix+'/'+channel, label=name+' · '+channel, rpm=number(p),
                                 percent=None if duty is None else round(duty*100/255),
                                 hardware_mode=number(d/(pwm+'_enable')), controllable=False))
        except OSError:
            continue
    return dict(sensors=sensors, fans=fans, warnings=[])


if __name__ == '__main__':
    print(json.dumps(collect()))
