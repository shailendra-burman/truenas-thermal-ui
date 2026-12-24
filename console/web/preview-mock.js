
const previewState={emergency:false,manual:{}};
window.fetch=async(path,opts={})=>{
 let value;
 if(path==='/api/control'){
  const d=JSON.parse(opts.body);if(d.action==='emergency')previewState.emergency=true;
  else if(d.action==='auto')delete previewState.manual[d.fan_id];
  else previewState.manual[d.fan_id]={percent:d.percent,until:Date.now()+60000};
  value={accepted:true};
 }else{
  const now=Date.now()/1000;const sensors=[{id:'cpu',label:'CPU package',kind:'motherboard',value:43},{id:'board',label:'Motherboard',kind:'motherboard',value:32},{id:'disk-a',label:'HDD · front cage',kind:'hdd',value:38},{id:'disk-b',label:'HDD · upper bays',kind:'hdd',value:36}];
  const fans=['demo/front','demo/upper'].map((id,i)=>{const m=previewState.manual[id];const duty=previewState.emergency?100:Math.max(77,m&&m.until>Date.now()?m.percent:0);return{id,label:i?'Upper drive fan':'Front intake',rpm:Math.round(duty*16),percent:duty,requested_percent:duty,controllable:true,manual_until:m?m.until/1000:null,manual_percent:m?m.percent:null,reason:previewState.emergency?'Emergency full speed':m&&m.until>Date.now()?'Timed manual request with thermal override':'Automatic temperature curve'};});
  value={demo:true,control_enabled:true,emergency:previewState.emergency,error:null,updated:now,warnings:[],sensors,fans,events:[{time:now,message:'Standalone simulated preview — no host access'}],history:Array.from({length:100},(_,i)=>({time:now-(99-i)*5,values:Object.fromEntries(sensors.map((s,j)=>[s.id,s.value+Math.sin(i/12+j)*1.2]))}))};
 }
 return {ok:true,json:async()=>value};
};
