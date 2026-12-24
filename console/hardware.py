"""Read-only inventory from Linux sysfs and procfs. No device probing."""
from pathlib import Path


def read(path):
    try:
        return Path(path).read_text().strip() or None
    except (OSError, UnicodeError):
        return None


def driver(path):
    try:
        return (path / 'driver').resolve(strict=True).name
    except OSError:
        return None


def inventory():
    dmi = Path('/sys/class/dmi/id')
    board = {k: read(dmi / k) for k in ('board_vendor', 'board_name', 'board_version',
                                       'bios_vendor', 'bios_version', 'bios_date',
                                       'product_name')}
    cpu = {}
    for line in (read('/proc/cpuinfo') or '').splitlines():
        if ':' not in line:
            continue
        k, v = (x.strip() for x in line.split(':', 1))
        if k in ('model name', 'cpu cores', 'siblings', 'flags') and k not in cpu:
            cpu[k] = v
    flags = set(cpu.pop('flags', '').split())
    cpu['virtualization'] = 'VT-x' if 'vmx' in flags else 'AMD-V' if 'svm' in flags else 'Not exposed'
    cpu['logical CPUs'] = sum(1 for line in (read('/proc/cpuinfo') or '').splitlines()
                              if line.startswith('processor') and ':' in line)
    memory = next((line.split(':', 1)[1].strip() for line in
                   (read('/proc/meminfo') or '').splitlines() if line.startswith('MemTotal:')), None)
    pci = []
    for p in sorted(Path('/sys/bus/pci/devices').glob('*')):
        pci.append(dict(address=p.name, vendor=read(p/'vendor'), device=read(p/'device'),
                        category=read(p/'class'), driver=driver(p),
                        link_speed=read(p/'current_link_speed'), link_width=read(p/'current_link_width'),
                        max_speed=read(p/'max_link_speed'), max_width=read(p/'max_link_width')))
    usb = []
    for p in sorted(Path('/sys/bus/usb/devices').glob('*')):
        vendor, product = read(p/'idVendor'), read(p/'idProduct')
        if vendor and product:
            usb.append(dict(port=p.name, vendor=vendor, device=product,
                            name=read(p/'product'), speed_mbps=read(p/'speed')))
    net = []
    for p in sorted(Path('/sys/class/net').glob('*')):
        net.append(dict(name=p.name, state=read(p/'operstate'), speed_mbps=read(p/'speed'),
                        driver=driver(p/'device')))
    disks = []
    for p in sorted(Path('/sys/class/block').glob('*')):
        if (p/'partition').exists() or p.name.startswith(('loop', 'ram', 'dm-', 'zram')):
            continue
        sectors = read(p/'size')
        disks.append(dict(name=p.name, model=read(p/'device/model'),
                          size_bytes=int(sectors)*512 if sectors and sectors.isdigit() else None,
                          rotational=read(p/'queue/rotational'),
                          transport_path=str((p/'device').resolve())))
    return dict(board=board, cpu=cpu, memory=memory, pci=pci, usb=usb, network=net, disks=disks)
