'use strict';
let token='',busy=false,last=null;const $=id=>document.getElementById(id);
function node(tag,cls,text){const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;}
async function api(path,data){const r=await fetch(path,{method:data?'POST':'GET',headers:{Authorization:'Bearer '+token,...(data?{'Content-Type':'application/json'}:{})},...(data?{body:JSON.stringify(data)}:{})});const out=await r.json();if(!r.ok)throw Error(out.error||'Request failed');return out;}
$('login-form').addEventListener('submit',e=>{e.preventDefault();token=$('token').value;$('token').value='';refresh();});
$('logout').onclick=()=>{token='';last=null;if(typeof hardwareLoaded!=='undefined')hardwareLoaded=false;$('dashboard').hidden=true;$('login').hidden=false;$('connection').textContent='Locked';};
$('full').onclick=async()=>{try{await api('/api/control',{action:'emergency'});await refresh();}catch(e){$('error').textContent=e.message;}};
function sensorCards(id,sensors){const el=$(id);el.replaceChildren();if(!sensors.length){el.append(node('p','hint','No readings exposed.'));return;}for(const s of [...sensors].sort((a,b)=>a.label.localeCompare(b.label,undefined,{numeric:true}))){const c=node('article','card');c.append(node('div','label',s.label));const v=s.value;c.append(node('div','value '+(v===null||s.state==='Unverified auxiliary input'?'':v>=50?'hot':v>=43?'warm':'ok'),v===null?'Unavailable':v.toFixed(1)+'°C'));c.append(node('div','sub',s.serial||s.state||'Sensor reading'));el.append(c);}}
function chart(history,sensors){const canvas=$('chart'),c=canvas.getContext('2d');c.clearRect(0,0,canvas.width,canvas.height);c.font='12px system-ui';const colors=['#74d8cf','#adadff','#ffbb74','#f797b4','#7fcbff','#d9df78'];const rows=history.slice(-180);const displayed=sensors.slice(0,6);$('legend').replaceChildren();for(let temp=20;temp<=80;temp+=20){let y=200-(temp/100)*180;c.strokeStyle='#2b3b50';c.beginPath();c.moveTo(42,y);c.lineTo(1090,y);c.stroke();c.fillStyle='#9eb1c8';c.fillText(temp+'°',5,y+4);}displayed.forEach((s,i)=>{c.strokeStyle=colors[i];c.lineWidth=2;c.beginPath();let gap=true;rows.forEach((r,j)=>{const v=r.values[s.id];if(v===null||v===undefined){gap=true;return;}const x=45+j/Math.max(1,rows.length-1)*1040,y=200-v/100*180;if(gap)c.moveTo(x,y);else c.lineTo(x,y);gap=false;});c.stroke();const label=node('span','',s.label);label.style.color=colors[i];$('legend').append(label);});}
function fanView(f,s,now=Date.now()/1000){
 const fresh=Number.isFinite(s.updated)&&now-s.updated<=35;
 const remaining=Math.max(0,Math.ceil((f.manual_until||0)-now));
 const locked=!f.controllable||!fresh||s.emergency||Boolean(s.error);
 const mode=!fresh?'Stale readings':s.emergency?'Emergency':s.error?'Controller fault':!f.controllable?'Monitor only':remaining?'Timed manual':'Automatic';
 const rpm=Number.isFinite(f.rpm)?Math.round(f.rpm):null;
 return {remaining,locked,mode,rpm,pwm:Number.isFinite(f.percent)?Math.round(f.percent):null,target:Number.isFinite(f.requested_percent)?Math.round(f.requested_percent):null};
}
function fanGraphic(rpm){
 const state=rpm===null?'unknown':rpm>0?'running':'stopped';
 const box=node('div','fan-visual '+state);
 const ns='http://www.w3.org/2000/svg';
 const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 100 100');svg.setAttribute('aria-hidden','true');
 const rim=document.createElementNS(ns,'circle');rim.setAttribute('cx','50');rim.setAttribute('cy','50');rim.setAttribute('r','45');rim.setAttribute('class','fan-rim');svg.append(rim);
 const rotor=document.createElementNS(ns,'g');rotor.setAttribute('class','fan-rotor');
 if(state==='running')rotor.style.animationDuration=Math.max(0.45,Math.min(2.5,1200/rpm))+'s';
 for(let i=0;i<5;i++){
  const blade=document.createElementNS(ns,'path');blade.setAttribute('d','M 48 46 C 34 40 29 21 41 16 C 54 12 62 24 55 43 Z');
  blade.setAttribute('transform','rotate('+i*72+' 50 50)');rotor.append(blade);
 }
 svg.append(rotor);
 const hub=document.createElementNS(ns,'circle');hub.setAttribute('cx','50');hub.setAttribute('cy','50');hub.setAttribute('r','9');hub.setAttribute('class','fan-hub');svg.append(hub);
 box.append(svg,node('span','fan-state',state==='running'?'Rotation detected':state==='stopped'?'Zero RPM reported':'RPM unavailable'));
 return box;
}
function fanCard(f,s){
 const v=fanView(f,s),c=node('article','card fan-card');
 const head=node('div','fan-heading');head.append(node('div','label',f.label),node('span','badge',v.mode));c.append(head);
 c.append(fanGraphic(v.rpm));
 c.append(node('div','value '+(v.rpm===0?'warm':''),v.rpm===null?'RPM unavailable':v.rpm.toLocaleString()+' RPM'));
 c.append(node('div','sub',s.demo?'Simulated tachometer':v.rpm===0?'Zero RPM reported · check fan operation':'Measured tachometer'));
 const metrics=node('dl','fan-metrics');
 for(const [name,value] of [['Reported PWM duty',v.pwm===null?'Unavailable':v.pwm+'%'],['Controller target',v.target===null?'Unavailable':v.target+'%']]){metrics.append(node('dt','',name),node('dd','',value));}c.append(metrics);
 if(f.hardware_mode===5)c.append(node('p','sub','Smart Fan IV automatic control'));
 const meter=node('progress','duty-meter');meter.max=100;meter.value=v.pwm??0;meter.setAttribute('aria-label',v.pwm===null?'PWM duty unavailable':'Reported PWM duty '+v.pwm+' percent');if(v.pwm===null)meter.hidden=true;c.append(meter);
 c.append(node('p','sub',f.reason||'Control channel has not been mapped.'));
 const timer=node('p','sub manual-timer');if(v.remaining){timer.dataset.until=f.manual_until;timer.textContent='Manual request expires in '+v.remaining+'s';}else timer.textContent=f.controllable?'Following the temperature curve':'Controls locked until this channel is verified';c.append(timer);
 const range=node('input'),label=node('label','sub');range.type='range';range.min=40;range.max=100;range.value=f.manual_percent??v.target??v.pwm??50;range.disabled=v.locked;range.id='speed-'+f.id.replace(/[^a-zA-Z0-9_-]/g,'-');label.htmlFor=range.id;const update=()=>{label.textContent='Manual minimum: '+range.value+'%';range.setAttribute('aria-valuetext',range.value+' percent minimum');};update();range.oninput=update;
 const actions=node('div','actions');for(const [text,action] of [['Apply for 60s','manual'],['Automatic','auto']]){const b=node('button',action==='auto'?'secondary':'',text);b.disabled=v.locked;b.onclick=async()=>{try{await api('/api/control',{action,fan_id:f.id,percent:Number(range.value)});$('error').textContent='Request accepted. Output updates on the next sample (up to 5 seconds).';b.blur();setTimeout(refresh,5500);}catch(e){$('error').textContent=e.message;}};actions.append(b);}c.append(label,range,actions,node('p','sub','PWM percentage is electrical duty, not a percentage of maximum RPM. Thermal protection can raise the target.'));return c;
}
function render(s){$('login').hidden=true;$('dashboard').hidden=false;$('connection').textContent=s.demo?'Simulated demo':s.error?'Needs attention':'Connected';$('banner').textContent=s.demo?'SIMULATED PREVIEW — temperatures and fan changes here do not represent or control your NAS.':s.control_enabled?'Hardware control is enabled for explicitly mapped chassis fans.':'Monitoring only — fan control is locked until hardware mappings are verified.';$('updated').textContent=s.updated?'Updated '+new Date(s.updated*1000).toLocaleTimeString():'';$('warnings').replaceChildren(...s.warnings.map(w=>node('p','',w)));if(s.emergency)$('banner').textContent+=' Emergency full speed is latched; an operator must review it before restarting control.';const stale=s.updated&&Date.now()/1000-s.updated>35;if(stale)$('connection').textContent='Readings stale';$('full').disabled=!s.control_enabled;sensorCards('board',s.sensors.filter(x=>!['hdd','ssd'].includes(x.kind)));sensorCards('disks',s.sensors.filter(x=>['hdd','ssd'].includes(x.kind)));const el=$('fans');el.replaceChildren();if(!s.fans.length)el.append(node('p','hint','No fan tachometers exposed.'));for(const f of s.fans)el.append(fanCard(f,s));chart(s.history,s.sensors);$('events').replaceChildren(...s.events.slice(0,12).map(e=>node('li','',new Date(e.time*1000).toLocaleTimeString()+' · '+e.message)));}
async function refresh(){if(!token||busy)return;busy=true;try{const s=await api('/api/status');last=s;$('error').textContent='';render(s);if(typeof hardwareLoaded!=='undefined'&&!hardwareLoaded)loadHardware();}catch(e){$('error').textContent=e.message;$('connection').textContent='Disconnected';if(last){$('updated').textContent='STALE — last successful sample '+new Date(last.updated*1000).toLocaleTimeString();$('full').disabled=true;for(const b of $('fans').querySelectorAll('button,input'))b.disabled=true;}}finally{busy=false;}}
// Preserve keyboard/slider interaction while editing; the server's protection loop is independent.
setInterval(()=>{if(!document.activeElement?.closest('#fans'))refresh();},5000);

setInterval(()=>{for(const t of document.querySelectorAll('.manual-timer[data-until]')){const n=Math.max(0,Math.ceil(Number(t.dataset.until)-Date.now()/1000));t.textContent=n?'Manual request expires in '+n+'s':'Manual request expired · awaiting next sample';}},1000);
if(typeof module!=='undefined')module.exports={fanView};
