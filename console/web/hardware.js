'use strict';
let hardwareLoaded=false;
const pciClasses={'01':'Storage','02':'Network','03':'Display','04':'Multimedia','06':'Bridge','0c':'USB / serial bus'};
const vendors={'0x8086':'Intel','0x1b21':'ASMedia','0x1b4b':'Marvell','0x10ec':'Realtek','0x10de':'NVIDIA','0x1002':'AMD'};
function hardwareTable(title,rows){
 const box=node('details','hardware-group'), heading=node('summary','',title+' ('+rows.length+')');
 box.append(heading);
 for(const row of rows){const line=node('p','hardware-row',row);box.append(line);}
 return box;
}
async function loadHardware(){
 try{
 const h=await api('/api/hardware'), root=$('hardware-data');root.replaceChildren();
 const board=h.board, cpu=h.cpu;
 root.append(node('p','', [board.board_vendor,board.board_name,'BIOS '+(board.bios_version||'unknown'),board.bios_date].filter(Boolean).join(' · ')));
 root.append(node('p','',[cpu['model name'],cpu['logical CPUs']+' logical CPUs',cpu.virtualization,'RAM '+(h.memory||'unknown')].filter(Boolean).join(' · ')));
 const mappings=h.fan_inventory||[];
 const fans=node('section','fan-inventory');fans.append(node('h3','','Physical fan headers'));
 fans.append(node('p','hint','Standard 4-pin PWM reference: 1 GND · 2 +12 V · 3 tachometer · 4 PWM. Verify the fan and header before wiring.'));
 if(!mappings.length)fans.append(node('p','hint','No physical fan mappings configured.'));
 for(const f of mappings){
  const card=node('article','card');
  card.append(node('div','label',f.header+' · '+(f.fan||'Fan unknown')));
  for(const [label,value] of [['Physical header',f.physical_header||'Unverified'],['Connector pins',f.connector_pins||'Unverified'],['Connection',f.connection_status],['RPM',Number.isFinite(f.rpm)?f.rpm+' RPM':'Unavailable'],['Cooling zone',f.cooling_zone||'Unverified'],['Zone evidence',f.zone_status]])card.append(node('p','sub',label+': '+value));
  fans.append(card);
 }
 root.append(fans);
 root.append(hardwareTable('PCI devices',h.pci.map(p=>[p.address,pciClasses[(p.category||'').slice(2,4)]||p.category,vendors[p.vendor]||p.vendor,p.device,p.driver,p.link_speed&&p.link_width?'Link '+p.link_speed+' ×'+p.link_width:null,p.max_speed&&p.max_width?'Max '+p.max_speed+' ×'+p.max_width:null].filter(Boolean).join(' · '))));
 root.append(hardwareTable('USB devices',h.usb.map(p=>[p.port,p.name,p.vendor+':'+p.device,p.speed_mbps&&p.speed_mbps+' Mb/s'].filter(Boolean).join(' · '))));
 root.append(hardwareTable('Network interfaces',h.network.map(p=>[p.name,p.state,p.driver,p.speed_mbps&&p.speed_mbps+' Mb/s'].filter(Boolean).join(' · '))));
 root.append(hardwareTable('Block devices',h.disks.map(p=>[p.name,p.model,p.size_bytes!==null?(p.size_bytes/1e12).toFixed(2)+' TB':null,p.rotational==='1'?'HDD':p.rotational==='0'?'Nonrotating':null].filter(Boolean).join(' · '))));
 hardwareLoaded=true;
 }catch(e){$('hardware-data').textContent='Inventory unavailable: '+e.message;}
}
$('hardware-refresh').onclick=loadHardware;
