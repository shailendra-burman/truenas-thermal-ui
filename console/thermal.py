"""Isolated NAS thermal console. No TrueNAS middleware or OS files are modified."""
import argparse
import copy
import hmac
import json
import math
import os
import re
import signal
import shlex
import subprocess
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from fan_inventory import fan_inventory

ROOT = Path(__file__).resolve().parent


def read_number(path, scale=1):
    try:
        return float(path.read_text().strip()) / scale
    except (OSError, ValueError):
        return None


def decision(temperatures, required_ids, now, manual=None, floor=50):
    """Missing/stale readings always override manual settings. All values are percent."""
    if not required_ids:
        return 100, 'No verified temperature sources selected'
    values = []
    for sensor_id in required_ids:
        s = temperatures.get(sensor_id)
        if not s or s.get('value') is None or now - s.get('sample_at', 0) > 35:
            return 100, 'A required temperature reading is unavailable or stale'
        if not math.isfinite(s['value']) or not -10 <= s['value'] <= 120:
            return 100, 'Invalid temperature reading'
        # Each input has its own conservative response range.
        low, high = (30, 45) if s.get('kind') == 'hdd' else (35, 65) if s.get('kind') == 'ssd' else (35, 75)
        values.append(max(floor, min(100, floor + (s['value'] - low) / (high - low) * (100-floor))))
    thermal = max(values)
    if thermal >= 100:
        return 100, 'Temperature protection'
    if manual and now < manual['until']:
        return max(thermal, manual['percent'], floor), 'Timed manual request with thermal override'
    return thermal, 'Automatic temperature curve'


class DemoBackend:
    writable = True
    def __init__(self):
        self.duty = {'demo/front': 65, 'demo/upper': 60}
    def sample(self):
        now = time.monotonic()
        sensors = [
            dict(id='demo/cpu', label='CPU package', kind='motherboard', value=43 + math.sin(now/40), sample_at=now),
            dict(id='demo/board', label='Motherboard', kind='motherboard', value=32, sample_at=now),
            dict(id='demo/disk-a', label='HDD · front cage', kind='hdd', value=38 + math.sin(now/60), sample_at=now),
            dict(id='demo/disk-b', label='HDD · upper bays', kind='hdd', value=36, sample_at=now)]
        fans = [dict(id=k, label='Front intake' if k.endswith('front') else 'Upper drive fan', rpm=round(v*16), percent=round(v), controllable=True) for k,v in self.duty.items()]
        return sensors, fans, []
    def write(self, fan_id, percent):
        self.duty[fan_id] = percent


class SSHMonitorBackend:
    """Read live sensors over SSH. Fan writes require a separately verified mapping."""
    writable = False

    def __init__(self, host, identity, known_hosts, labels):
        if not re.fullmatch(r'[a-zA-Z0-9_.-]+@[a-zA-Z0-9_.-]+', host):
            raise ValueError('Invalid SSH destination')
        self.command = ['ssh', '-F', '/dev/null', '-o', 'BatchMode=yes',
                        '-o', 'IdentitiesOnly=yes', '-i', identity,
                        '-o', 'StrictHostKeyChecking=yes', '-o', 'HostKeyAlias=truenas-office',
                        '-o', 'UserKnownHostsFile='+known_hosts, '-o', 'ConnectTimeout=5',
                        host, 'python3 -']
        self.source = (ROOT/'collect_hwmon.py').read_text()
        self.labels = labels

    def sample(self):
        result = subprocess.run(self.command, input=self.source, capture_output=True, text=True, timeout=15)
        if result.returncode:
            raise RuntimeError('SSH sensor read failed: '+result.stderr.strip()[:200])
        data = json.loads(result.stdout)
        for sensor in data['sensors']:
            if sensor.get('serial') in self.labels:
                sensor['label'] = self.labels[sensor['serial']]
        return data['sensors'], data['fans'], data['warnings']


class LinuxBackend:
    """Reads hwmon and optional explicitly configured SMART devices; never probes ports."""
    def __init__(self, config, sysroot='/sys/class/hwmon'):
        self.config = config
        self.sysroot = Path(sysroot)
        self.mapping = {}
        self.writable = bool(config.get('enable_control', False))
        self.control_config = config.get('fans', [])
        self.validate()

    def validate(self):
        if not self.writable:
            return
        if not self.control_config:
            raise ValueError('Control requires an explicit fan mapping')
        ids = set()
        locations = set()
        for f in self.control_config:
            if not f.get('verified') or f.get('role') != 'chassis':
                raise ValueError('Only physically verified chassis fan mappings may be controlled')
            if not f.get('sources') or not 40 <= f.get('minimum_percent', 50) <= 100:
                raise ValueError('Each fan needs temperature sources and a 40% or higher minimum')
            if not re.fullmatch(r'pwm[1-7]', f.get('pwm', '')) or not re.fullmatch(r'fan[1-9][0-9]*_input', f.get('tach', '')):
                raise ValueError('Invalid PWM/tach attribute')
            if f.get('manual_enable_value') != 1 or f.get('full_speed_validated') is not True:
                raise ValueError('Validate driver manual mode and full speed before control')
            key=(f.get('device_path'),f.get('pwm'))
            if key in locations or f.get('id') in ids:
                raise ValueError('Duplicate fan mapping')
            locations.add(key); ids.add(f.get('id'))

    def directories(self):
        result=[]
        for d in sorted(self.sysroot.glob('hwmon*')):
            try:
                name=(d/'name').read_text().strip()
                real=d.resolve(strict=True)
                result.append((d,real,name))
            except OSError:
                continue
        return result

    def drive_identity(self, hwmon_real):
        """Match drivetemp to its block device using existing sysfs and udev data."""
        device = hwmon_real.parent.parent
        for block in Path('/sys/class/block').glob('*'):
            try:
                if (block/'partition').exists() or (block/'device').resolve(strict=True) != device:
                    continue
                major_minor = (block/'dev').read_text().strip()
                props = {}
                try:
                    for line in (Path('/run/udev/data')/('b'+major_minor)).read_text().splitlines():
                        if line.startswith('E:') and '=' in line:
                            key, value = line[2:].split('=', 1)
                            props[key] = value
                except OSError:
                    pass
                serial = props.get('ID_SERIAL_SHORT')
                model = props.get('ID_MODEL', '').replace('_', ' ')
                rotational = (block/'queue/rotational').read_text().strip() == '1'
                label = self.config.get('disk_labels', {}).get(serial) if serial else None
                return dict(label=label or ' · '.join(x for x in (block.name, model, serial) if x),
                            serial=serial, kind='hdd' if rotational else 'ssd')
            except OSError:
                continue
        return {}

    def sample(self):
        now=time.monotonic(); sensors=[]; fans=[]; warnings=[]; new_mapping={}
        for d,real,name in self.directories():
            prefix=str(real.parent.parent) if real.parent.name=='hwmon' else str(real)
            kind='ssd' if name=='nvme' else 'hdd' if name=='drivetemp' else 'motherboard'
            identity=self.drive_identity(real) if name=='drivetemp' else {}
            if identity.get('serial') in self.config.get('disk_labels', {}):
                identity['label']=self.config['disk_labels'][identity['serial']]
            kind=identity.get('kind',kind)
            for p in sorted(d.glob('temp*_input')):
                label_path=p.with_name(p.name.replace('_input','_label'))
                try:label=label_path.read_text().strip()
                except OSError:label=p.name.replace('_input','')
                value=read_number(p,1000)
                if value is not None and (not math.isfinite(value) or not -10 <= value <= 120):value=None
                sensors.append(dict(id=prefix+'/'+p.name,label=identity.get('label') or name+' · '+label,
                                    serial=identity.get('serial'),kind=kind,value=value,sample_at=now))
            for p in sorted(d.glob('fan*_input')):
                f=next((f for f in self.control_config if f.get('device_path')==prefix and f.get('chip')==name and f.get('tach')==p.name),None)
                key=f['id'] if f else prefix+'/'+p.name
                pwm_name=f['pwm'] if f else 'pwm'+p.name.removeprefix('fan').removesuffix('_input')
                duty=read_number(d/pwm_name)
                mode=read_number(d/(pwm_name+'_enable'))
                enabled=bool(self.writable and f)
                fans.append(dict(id=key,label=f.get('label',key) if f else name+' · '+p.name,rpm=read_number(p),percent=None if duty is None else round(duty/255*100),hardware_mode=mode,controllable=enabled))
                if enabled:new_mapping[key]=(real,f)
        self.mapping=new_mapping
        if self.writable and set(new_mapping)!={f['id'] for f in self.control_config}:
            raise RuntimeError('A verified fan/tachometer mapping is unavailable')
        # SMART polling is opt-in, configured by stable by-id path. -n standby avoids spin-up.
        for disk in self.config.get('disks',[]):
            path=disk.get('path','')
            if disk.get('serial') and any(s.get('serial')==disk['serial'] for s in sensors):
                continue
            if not path.startswith('/dev/disk/by-id/') or '..' in Path(path).parts:
                warnings.append('Invalid disk path in configuration');continue
            value=None; state='unavailable'; serial=None
            try:
                r=subprocess.run(['smartctl','-n','standby,2','-A','-i','-j',path],capture_output=True,text=True,timeout=8)
                data=json.loads(r.stdout);serial=data.get('serial_number')
                if disk.get('serial') and serial!=disk['serial']:
                    state='identity mismatch'
                else:
                    value=data.get('temperature',{}).get('current')
                    state='measured' if isinstance(value,(int,float)) else 'standby or unavailable'
            except (OSError, ValueError, subprocess.TimeoutExpired):pass
            sensors.append(dict(id=disk['id'],label=disk.get('label',disk['id']),kind=disk.get('kind','hdd'),value=value,sample_at=now,state=state,serial=serial))
        if not sensors:warnings.append('No host sensors are exposed to this app')
        return sensors,fans,warnings

    def write(self, fan_id, percent):
        if not self.writable or fan_id not in self.mapping:
            raise PermissionError('Fan control is locked')
        real,f=self.mapping[fan_id]
        # Never follow a caller-provided path or depend on a changing hwmon index.
        current=[(p,n) for _,p,n in self.directories() if (str(p.parent.parent) if p.parent.name=='hwmon' else str(p))==f['device_path'] and n==f['chip']]
        if len(current)!=1:raise RuntimeError('Verified hardware path disappeared')
        value=round(max(f['minimum_percent'], min(100,percent))*255/100)
        # Preload full duty BEFORE leaving firmware control, then set requested duty.
        real=current[0][0]
        pwm=real/f['pwm']; enable=real/(f['pwm']+'_enable')
        if read_number(enable)!=1:
            pwm.write_text('255\n');enable.write_text('1\n')
        pwm.write_text(str(value)+'\n')
        if read_number(pwm)!=value or read_number(enable)!=1:
            raise RuntimeError('Fan command readback failed')


class Controller:
    def __init__(self, backend, config=None):
        self.config=config or {};self.backend=backend;self.lock=threading.RLock();self.stop=threading.Event()
        self.manual={};self.events=deque(maxlen=100);self.history=deque(maxlen=720)
        self.current={'sensors':[],'fans':[],'warnings':['Waiting for first sample'],'updated':None}
        self.emergency=False;self.last_rpm_ok={};self.last_reason={};self.error=None
    def event(self, message):
        if not self.events or self.events[0]['message']!=message:
            self.events.appendleft(dict(time=time.time(),message=message))
    def full_speed(self):
        errors=[]
        for f in self.current['fans']:
            if f.get('controllable'):
                try:self.backend.write(f['id'],100)
                except Exception as e:errors.append(f['label']+': '+str(e))
        return errors
    def tick(self):
        sensors,fans,warnings=self.backend.sample();now=time.monotonic()
        with self.lock:
            self.current=dict(sensors=sensors,fans=fans,warnings=warnings,updated=time.time())
            by_id={s['id']:s for s in sensors}
            for f in fans:
                if not f.get('controllable'):continue
                if isinstance(self.backend,DemoBackend):
                    sources=['demo/cpu','demo/disk-a','demo/disk-b'];floor=50
                else:
                    cfg=next(c for c in self.backend.control_config if c['id']==f['id'])
                    sources=cfg['sources'];floor=cfg['minimum_percent']
                duty,reason=decision(by_id,sources,now,self.manual.get(f['id']),floor)
                if self.emergency or self.error:duty,reason=100,'Emergency full speed' if self.emergency else 'Controller fault'
                if f.get('rpm') is not None and f['rpm']>0:self.last_rpm_ok[f['id']]=now
                else:
                    self.last_rpm_ok.setdefault(f['id'],now)
                    if now-self.last_rpm_ok[f['id']]>20:
                        duty,reason=100,'Fan RPM missing or stalled';warnings.append(f['label']+': verify the fan is spinning')
                try:self.backend.write(f['id'],duty)
                except Exception as e:
                    self.error=str(e);self.event('Control fault: '+str(e));self.full_speed();raise
                f.update(requested_percent=round(duty),reason=reason,manual_until=self.manual.get(f['id'],{}).get('wall_until'),manual_percent=self.manual.get(f['id'],{}).get('percent'))
                if self.last_reason.get(f['id'])!=reason:self.event(f['label']+': '+reason);self.last_reason[f['id']]=reason
            self.history.append(dict(time=time.time(),values={s['id']:s['value'] for s in sensors}))
    def loop(self):
        while not self.stop.is_set():
            try:self.tick()
            except Exception as e:
                with self.lock:
                    self.error=str(e);self.current['warnings']=['Sensor/control failure: '+str(e)];self.event('Sensor/control failure: '+str(e));self.full_speed()
            self.stop.wait(5)
        with self.lock:self.full_speed()
    def command(self, data):
        action=data.get('action')
        with self.lock:
            if action=='emergency':
                self.emergency=True;self.manual.clear();errors=self.full_speed();self.event('Emergency full speed requested')
                if errors:raise RuntimeError('; '.join(errors))
                return
            if action not in ('auto','manual'):raise ValueError('Unknown action')
            fid=data.get('fan_id');f=next((f for f in self.current['fans'] if f['id']==fid),None)
            if not f or not f.get('controllable'):raise PermissionError('Fan is not verified for control')
            if action=='auto':
                self.manual.pop(fid,None)
                # Emergency/fault are deliberately latched until process restart/review.
                self.event(f['label']+': automatic mode requested');return
            value=data.get('percent')
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not 40<=value<=100:
                raise ValueError('Manual request must be 40–100 percent')
            self.manual[fid]=dict(percent=value,until=time.monotonic()+60,wall_until=time.time()+60)
            self.event(f['label']+': 60-second manual request')
    def snapshot(self):
        with self.lock:return copy.deepcopy(dict(**self.current,demo=isinstance(self.backend,DemoBackend),control_enabled=self.backend.writable,emergency=self.emergency,error=self.error,events=list(self.events),history=list(self.history)))


def make_handler(controller, token):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def reply(self, code, body, mime='application/json'):
            raw=body if isinstance(body,bytes) else json.dumps(body).encode()
            self.send_response(code);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(raw)))
            self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers();self.wfile.write(raw)
        def authenticated(self):
            provided=self.headers.get('Authorization','')
            return hmac.compare_digest(provided,'Bearer '+token)
        def do_GET(self):
            path=urlsplit(self.path).path
            if path=='/healthz':return self.reply(200,{'running':True})
            if path=='/api/hardware':
                if not self.authenticated():return self.reply(401,{'error':'Sign in with the app access token'})
                from hardware import inventory
                data=inventory()
                data['fan_inventory']=fan_inventory(controller.config,controller.snapshot().get('fans',[]))
                return self.reply(200,data)
            if path=='/api/status':
                if not self.authenticated():return self.reply(401,{'error':'Sign in with the app access token'})
                return self.reply(200,controller.snapshot())
            files={'/':'index.html','/app.js':'app.js','/hardware.js':'hardware.js','/style.css':'style.css'}
            if path not in files:return self.reply(404,{'error':'Not found'})
            ext=files[path].split('.')[-1];mime={'html':'text/html; charset=utf-8','js':'text/javascript','css':'text/css'}[ext]
            self.reply(200,(ROOT/'web'/files[path]).read_bytes(),mime)
        def do_POST(self):
            if urlsplit(self.path).path!='/api/control':return self.reply(404,{'error':'Not found'})
            if not self.authenticated():return self.reply(401,{'error':'Authentication required'})
            # Reject browser cross-origin control; tokens are never accepted in URLs or cookies.
            origin=self.headers.get('Origin')
            if origin and urlsplit(origin).netloc!=self.headers.get('Host'):
                return self.reply(403,{'error':'Cross-origin control rejected'})
            if self.headers.get('Content-Type','').split(';')[0]!='application/json':return self.reply(415,{'error':'JSON required'})
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=4096:raise ValueError('Invalid request size')
                data=json.loads(self.rfile.read(n))
                if not isinstance(data,dict):raise ValueError('JSON object required')
                controller.command(data)
                self.reply(200,{'accepted':True,'note':'Thermal protection can override requested speed'})
            except PermissionError as e:self.reply(403,{'error':str(e)})
            except (ValueError,TypeError) as e:self.reply(400,{'error':str(e)})
            except Exception as e:self.reply(503,{'error':str(e)})
    return Handler


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--discover',action='store_true');parser.add_argument('--demo',action='store_true');parser.add_argument('--ssh-host');parser.add_argument('--ssh-identity');parser.add_argument('--ssh-known-hosts');parser.add_argument('--config',default='config.json');parser.add_argument('--host',default='127.0.0.1');parser.add_argument('--port',type=int,default=8099);args=parser.parse_args()
    if args.discover:
        sensors,fans,warnings=LinuxBackend({}).sample()
        print(json.dumps(dict(sensors=sensors,fans=fans,warnings=warnings),indent=2));return
    token=os.environ.get('THERMAL_TOKEN','')
    if args.demo:
        token=token or 'local-demo';backend=DemoBackend()
    else:
        if len(token)<24:parser.error('Set THERMAL_TOKEN to a unique token of at least 24 characters')
        config=json.loads(Path(args.config).read_text())
        if args.ssh_host:
            if not args.ssh_identity or not args.ssh_known_hosts:
                parser.error('SSH monitoring requires an identity and known hosts file')
            if args.host not in ('127.0.0.1','::1'):
                parser.error('SSH monitoring binds only to loopback')
            backend=SSHMonitorBackend(args.ssh_host,args.ssh_identity,args.ssh_known_hosts,config.get('disk_labels',{}))
        else:
            backend=LinuxBackend(config)
    if args.demo and args.host not in ('127.0.0.1','::1'):parser.error('Demo binds only to loopback')
    controller=Controller(backend, {} if args.demo else config);server=ThreadingHTTPServer((args.host,args.port),make_handler(controller,token))
    thread=threading.Thread(target=controller.loop,daemon=True);thread.start()
    def shutdown(*_):controller.stop.set();threading.Thread(target=server.shutdown,daemon=True).start()
    signal.signal(signal.SIGTERM,shutdown);signal.signal(signal.SIGINT,shutdown)
    print('NAS Thermal Console at http://'+args.host+':'+str(server.server_port),flush=True)
    if args.demo:print('SIMULATED DEMO — token: local-demo (unless overridden)',flush=True)
    try:server.serve_forever(poll_interval=0.5)
    finally:
        controller.stop.set();thread.join(timeout=40);server.server_close()
        with controller.lock:controller.full_speed()

if __name__=='__main__':main()
