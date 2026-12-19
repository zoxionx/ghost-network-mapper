'use strict';
const $ = id => document.getElementById(id);
let inventory=null, usage=null, paused=false, busy=false, stamp=0, range=60;
$('query').value=new URLSearchParams(location.search).get('q')||'';
let tab='devices', page=0, selected=null, historyRows=[], graphRows=[];
const fmt = n => Number(n).toLocaleString();
function units(n,base,names){
  if(!Number.isFinite(n))return '—';
  let i=0;
  while(n>=base && i<names.length-1){n/=base;i++}
  return (i ? n.toFixed(n>=100?0:1) : Math.round(n))+' '+names[i];
}
const bytes=n=>units(n,1024,['B','KiB','MiB','GiB','TiB','PiB']);
const bits=n=>units(n,1000,['b/s','kb/s','Mb/s','Gb/s','Tb/s']);
const when=x=>x?String(x).replace('T',' ').split('.')[0]:'Unknown';
const clock=x=>new Date(x*1000).toLocaleTimeString([], {hour12:false});
function node(tag,text,cls){
  const el=document.createElement(tag);
  if(text!==undefined && text!==null)el.textContent=text;
  if(cls)el.className=cls;
  return el;
}
function put(p,tag,text,cls){const e=node(tag,text,cls);p.append(e);return e}
function clear(id){const e=$(id);e.replaceChildren();return e}
function label(p,title,value,cls){
  const item=put(p,'div');put(item,'small',title);put(item,'strong',value,cls);
}
function metric(title,value,detail,cls){
  const c=put($('metrics'),'div',null,'card');
  put(c,'span',title);put(c,'strong',value,cls);put(c,'small',detail);
}
function button(p,text,fn,cls='link'){
  const b=put(p,'button',text,cls);b.onclick=fn;return b;
}
function bars(id,items,limit,format,empty){
  const p=clear(id);
  if(!items.length){put(p,'div',empty,'empty');return}
  const top=items.sort((a,b)=>b[1]-a[1]).slice(0,limit);
  top.forEach(([name,value])=>{
    const row=put(p,'div',null,'barrow');
    put(row,'span',name).title=name;put(row,'b',format(value));
    const m=put(p,'meter');m.min=0;m.max=Math.max(1,top[0][1]);m.value=value;m.setAttribute('aria-label',name);
  });
}
function counts(strings){
  const m=new Map();for(const key of strings)m.set(key,(m.get(key)||0)+1);return Array.from(m);
}
function draw(canvas,data,hist=false){
  const w=canvas.clientWidth,h=canvas.clientHeight;if(!w||!h)return;
  const dpr=Math.min(2,window.devicePixelRatio||1);
  canvas.width=w*dpr;canvas.height=h*dpr;
  const c=canvas.getContext('2d');c.scale(dpr,dpr);
  c.font='11px system-ui';c.fillStyle='#9aafc5';c.lineWidth=1;
  canvas.onmousemove=null;
  if(!data.length){
    c.textAlign='center';c.fillText(hist?'Waiting for scan reports':'Waiting for interface samples',w/2,h/2);return;
  }
  const left=hist?34:69, bottom=h-24, wide=w-left-10, high=bottom-13;
  const peak=Math.max(1,...data.map(r=>Math.max(r[1],r[2]||0)));
  const steps=hist?Math.min(3,peak):3;
  const max=hist?Math.ceil(peak/steps)*steps:Math.max(3,peak*1.12);
  c.textAlign='right';
  for(let i=0;i<=steps;i++){
    const y=bottom-high*i/steps;
    c.fillText(hist?fmt(max*i/steps):bits(max*i/steps),left-7,y+4);
    c.strokeStyle='#293747';c.beginPath();c.moveTo(left,y);c.lineTo(w-6,y);c.stroke();
  }
  const from=data[0][0],to=data[data.length-1][0];
  const x=i=>left+wide*(hist?(i+.5)/data.length:(data[i][0]-from)/Math.max(1,to-from));
  const y=(i,k)=>bottom-high*data[i][k]/max;
  if(hist){
    const width=Math.min(34,wide/data.length*.65);
    data.forEach((r,i)=>{c.fillStyle=i===data.length-1?'#54dfbe':'#529adb';c.fillRect(x(i)-width/2,y(i,1),width,bottom-y(i,1))});
  }else{
    for(const [k,color] of [[1,'#54dfbe'],[2,'#ad9aff']]){
      c.strokeStyle=color;c.lineWidth=2;c.lineJoin='round';c.beginPath();
      data.forEach((r,i)=>{if(!i||r[0]-data[i-1][0]>3)c.moveTo(x(i),y(i,k));else c.lineTo(x(i),y(i,k))});
      c.stroke();c.fillStyle=color;c.beginPath();c.arc(x(data.length-1),y(data.length-1,k),3,0,Math.PI*2);c.fill();
    }
  }
  c.fillStyle='#9aafc5';c.textAlign='left';c.fillText(hist?'Oldest':clock(from),left,h-4);
  c.textAlign='right';c.fillText(hist?'Latest':clock(to),w-6,h-4);
  canvas.onmousemove=e=>{
    const dx=e.clientX-canvas.getBoundingClientRect().left;
    let i=0;data.forEach((r,j)=>{if(Math.abs(dx-x(j))<Math.abs(dx-x(i)))i=j});
    const r=data[i];
    if(hist){
      const a=inventory.history[i];$('historynote').textContent=when(a.time)+' · '+r[1]+' addresses · '+(a.open===null?'No port results':a.open+' open on '+a.checked+' checked devices');
    }else if(canvas.id==='traffic')$('sample').textContent=clock(r[0])+' · ↓ '+bits(r[1])+' · ↑ '+bits(r[2]);
    else canvas.title=clock(r[0])+' · ↓ '+bits(r[1])+' · ↑ '+bits(r[2]);
  };
}
function recent(rows){
  if(!rows.length)return [];
  const end=rows[rows.length-1][0];return rows.filter(x=>x[0]>end-range);
}
function devices(){return inventory?.scan?.devices||[]}
function seen(d){return usage?.devices?.[d.ip]}
function volume(d){const v=seen(d);return v?v.rx+v.tx:-1}
function deviceName(d){return d.name!=='Unknown'?d.name:d.model!=='Unknown'?d.model:d.ip||'Unknown'}
function groupChart(){
  const by=$('group').value;
  if(by==='usage'){
    $('breaknote').textContent='Observed IPv4 sent + received by inventory address';
    bars('groups',devices().filter(d=>seen(d)).map(d=>[deviceName(d)+' · '+d.ip,volume(d)]),4,bytes,
         usage?.device_status==='off'?'Optional device accounting is off.':'No inventory traffic observed yet.');
  }else{
    $('breaknote').textContent='Addresses grouped by '+$('group').selectedOptions[0].text.toLowerCase();
    bars('groups',counts(devices().map(d=>d[by]||'Unknown')),4,fmt,'No device records available.');
  }
}
function portText(d){return d.ports.length?d.ports.map(p=>p.port+'/'+p.protocol).join(', '):d.port_status}
function openCount(scan){
  return scan?.open===null||!scan?'—':fmt(scan.open);
}
function renderGraphs(){
  const scan=inventory.scan, u=usage, last=u.history[u.history.length-1], ok=last&&!u.error;
  clear('metrics');
  metric('Devices in report',scan?fmt(scan.devices.length):'—',scan?scan.devices.filter(d=>d.state==='up').length+' reported up':'Awaiting first report');
  metric('Open ports',openCount(scan),scan?.checked?scan.checked+' devices with results':'No completed checks','gold');
  metric('Received',ok?bytes(u.totals.rx):'—',ok?bits(last[1])+' now':'Waiting for samples','teal');
  metric('Sent',ok?bytes(u.totals.tx):'—',ok?bits(last[2])+' now':'Waiting for samples','purple');
  $('iface').textContent=(u.interface||'No interface selected')+' · Kali interface totals since '+clock(u.started);
  const legend=clear('rate');
  put(legend,'strong','Receive  '+(ok?bits(last[1]):'—'),'teal dot');put(legend,'strong','Send  '+(ok?bits(last[2]):'—'),'purple dot');
  graphRows=recent(u.history); draw($('traffic'),graphRows);
  if(!$('traffic').matches(':hover') || !$('sample').textContent)$('sample').textContent=graphRows.length?'Peak receive '+bits(Math.max(...graphRows.map(r=>r[1])))+' · Peak send '+bits(Math.max(...graphRows.map(r=>r[2]))):'Collecting one sample per second';
  const strip=clear('totals');
  for(const [key,labelText] of [['rx_packets','Packets in'],['tx_packets','Packets out']])label(strip,labelText,ok?fmt(u.totals[key]):'—');
  label(strip,'Drops',ok?fmt(u.totals.rx_drops+u.totals.tx_drops):'—');
  label(strip,'Errors',ok?fmt(u.totals.rx_errors+u.totals.tx_errors):'—');
  groupChart();
}
function renderScan(){
  const s=inventory.scan;
  $('scaninfo').textContent=s?[s.network||'Network unknown',when(s.time),s.duration?s.duration+' s scan':''].filter(Boolean).join('  ·  '):'Waiting for a completed scan in the reports folder.';
  const failed=devices().filter(d=>d.port_status==='Failed').length;
  $('portnote').textContent=s?.checked?'Open device/port pairs'+(s.range?' · Range '+s.range:''):'No completed port results';
  if(failed)$('portnote').textContent+=' · '+failed+' failed';
  bars('services',counts(devices().flatMap(d=>d.ports.map(p=>p.service+' · '+p.port+'/'+p.protocol))),6,fmt,
       s?.checked?'No open ports were reported on checked devices.':'Open ports appear when a saved report includes port results.');
  historyRows=inventory.history.map((r,i)=>[i,r.count]);draw($('history'),historyRows,true);
  $('historynote').textContent=historyRows.length?historyRows.length+' reports · Hover over a bar for details':'No scan history';
}
function changeTab(key){
  tab=key;page=0;for(const b of $('tabs').children)b.classList.toggle('active',b.dataset.tab===tab);renderTable();
}
function makeTable(parent,headers){
  const t=put(parent,'table'),head=put(put(t,'thead'),'tr');
  headers.forEach(h=>put(head,'th',h));return put(t,'tbody');
}
function cell(row,value,note){
  const c=put(row,'td',value);if(note)put(c,'small',note);c.title=[value,note].filter(Boolean).join(' · ');return c;
}
function renderTable(){
  const q=$('query').value.trim().toLowerCase(), sort=$('sort').value;
  const rows=[];
  devices().forEach((d,i)=>{
    const fields=[d.name,d.hostname,d.ip,d.mac,d.os,d.family,d.manufacturer,d.model,d.adapter_vendor].join(' ').toLowerCase();
    if(tab==='devices'){
      if(fields.includes(q)||d.ports.some(p=>(p.port+'/'+p.protocol+' '+p.service).toLowerCase().includes(q)))rows.push({d,i});
    }else d.ports.forEach(p=>{if((fields+' '+p.port+'/'+p.protocol+' '+p.service).toLowerCase().includes(q))rows.push({d,i,p})});
  });
  rows.sort((a,b)=>{
    if(sort==='name')return deviceName(a.d).localeCompare(deviceName(b.d));
    if(sort==='usage')return volume(b.d)-volume(a.d);
    if(sort==='ports')return b.d.ports.length-a.d.ports.length;
    return a.d.ip.localeCompare(b.d.ip,'en',{numeric:true})||(a.p?.port||0)-(b.p?.port||0);
  });
  const table=clear('table');
  const per=20, total=Math.max(1,Math.ceil(rows.length/per));page=Math.max(0,Math.min(page,total-1));
  $('prev').disabled=page===0;$('next').disabled=page>=total-1;
  $('pageinfo').textContent='Page '+(page+1)+' of '+total;
  $('summary').textContent=fmt(rows.length)+(tab==='devices'?' devices':' open device/port pairs')+' · Select a name to view details';
  if(!rows.length){put(table,'div',q?'No matching records.':tab==='ports'?'No open port records available.':'No devices in this report.','empty');return}
  const body=makeTable(table,tab==='devices'?['Device / IP','Model','Adapter vendor','OS','Open ports','Observed RX / TX']:['Device / IP','Port','Protocol','Service label','State']);
  for(const {d,i,p} of rows.slice(page*per,(page+1)*per)){
    const row=put(body,'tr'),first=put(row,'td');
    button(first,deviceName(d),()=>showDevice(i));put(first,'small',deviceName(d)===d.ip?d.state:d.ip);
    if(p){cell(row,p.port);cell(row,p.protocol.toUpperCase());cell(row,p.service);cell(row,'Open').className='teal'}
    else{
      cell(row,d.model,d.manufacturer==='Unknown'?d.model_source:d.manufacturer+' · '+d.model_source);
      cell(row,d.adapter_vendor,d.mac||d.mac_type);cell(row,d.family||d.os||'Unknown',d.accuracy?d.accuracy+'% confidence':'');
      cell(row,portText(d),d.ports.length?d.ports.length+' open':'');
      const v=seen(d);cell(row,v?bytes(v.rx)+' / '+bytes(v.tx):usage.device_status==='off'?'Accounting off':'No observation');
    }
  }
}
function showDevice(i){
  const d=devices()[i];if(!d)return;
  selected=[d.ip,d.mac];$('device-title').textContent=deviceName(d);
  const b=clear('device-body'),grid=put(b,'div',null,'grid');
  for(const [field,value] of [['IP address',d.ip],['Last reported state',d.state],['Hostname',d.hostname],['MAC address',d.mac],['Manufacturer',d.manufacturer+' · '+d.manufacturer_source],['Model',d.model+' · '+d.model_source],['Adapter vendor',d.adapter_vendor],['MAC type',d.mac_type],['OS estimate',d.os],['OS family',d.family],['OS confidence',d.accuracy?d.accuracy+'%':''],['Scan timestamp',when(inventory.scan.time)]])label(grid,field,value||'Unknown');
  put(b,'h3','Observed IPv4 usage');put(b,'div').id='device-usage';
  put(b,'h3','Open ports · '+(d.ports.length||d.port_status));
  if(d.ports.length){
    const wrap=put(b,'div',null,'scroll'),body=makeTable(wrap,['Port','Protocol','Service label','State']);
    for(const p of d.ports){const r=put(body,'tr');[p.port,p.protocol.toUpperCase(),p.service,'Open'].forEach(x=>cell(r,x))}
  }
  put(b,'p',Object.entries(d.states).map(([k,v])=>k+' '+v).join(' · '));
  put(b,'p','Service names are reported labels. Hostname hints and OS estimates can be inaccurate.');
  if(!$('detail').open)$('detail').showModal();renderDevice();
}
function renderDevice(){
  if(!selected||!$('device-usage'))return;
  const box=clear('device-usage'),v=usage.devices[selected[0]];
  if(!v){put(box,'div',usage.device_status==='off'?'Optional device accounting is off.':'No traffic observed for this address.','empty');return}
  const strip=put(box,'div',null,'legend');put(strip,'strong','Received '+bytes(v.rx),'teal');put(strip,'strong','Sent '+bytes(v.tx),'purple');
  put(box,'p','Last observed '+clock(v.seen)+' · Visible IP traffic only');
  if(v.history.length){const canvas=put(put(box,'div',null,'plot short'),'canvas');draw(canvas,v.history)}
}
function drawAll(){
  if(!inventory||!usage)return;
  if(usage.wifi?.enabled)wifiDraw(usage.wifi);
  renderGraphs();draw($('history'),historyRows,true);renderDevice();
}
let wifiBusy=false;
function wifiDraw(data){
  const canvas=$('wifi-plot'), w=canvas.clientWidth,h=canvas.clientHeight;
  if(!w||!h)return;
  const ratio=Math.min(2,window.devicePixelRatio||1);
  canvas.width=w*ratio;canvas.height=h*ratio;
  const c=canvas.getContext('2d');c.scale(ratio,ratio);c.font='11px system-ui';
  const client=data.status.client.startsWith('Listening'),radio=data.status.radio.startsWith('Listening');
  canvas.onmousemove=null;
  if(!client&&!radio){
    c.fillStyle='#9aafc5';c.textAlign='center';c.fillText('No active event source',w/2,h/2);return;
  }
  const left=26, pitch=(w-left-3)/60, floor=h-23;
  const peak=Math.max(2,...data.history.map(r=>Math.max(r[1],r[2])));
  const max=Math.ceil(peak/2)*2, unit=(floor-12)/max;
  for(const tick of [0,max/2,max]){
    const y=floor-tick*unit;
    c.fillStyle='#9aafc5';c.textAlign='right';c.fillText(String(tick),left-6,y+4);
    c.strokeStyle='#293747';c.beginPath();c.moveTo(left,y);c.lineTo(w-3,y);c.stroke();
  }
  data.history.forEach((row,i)=>{
    for(const k of [1,2]){
      if(!row[k])continue;
      c.fillStyle=k===1?'#54dfbe':'#ad9aff';
      c.fillRect(left+i*pitch+(k-1)*pitch/2,floor-row[k]*unit,Math.max(1,pitch*.44),row[k]*unit);
    }
  });
  c.fillStyle='#9aafc5';c.textAlign='left';c.fillText(Math.min(60,Math.max(0,data.history[59][0]-data.started))+'s observed',left,h-4);c.textAlign='right';c.fillText('Now',w-3,h-4);
  canvas.onmousemove=e=>{
    const pos=Math.floor((e.clientX-canvas.getBoundingClientRect().left-left)/pitch);
    const row=data.history[pos];
    if(row)canvas.title=clock(row[0])+' · '+(client?row[1]+' client events ':'')+(radio?row[2]+' radio frames':'');
  };
}
function wifiRender(){
  const data=usage?.wifi||{enabled:false}, btn=$('wifi-switch'),badge=$('wifi-badge');
  $('wifi-data').hidden=!data.enabled;
  btn.setAttribute('aria-pressed',String(data.enabled));
  btn.textContent=data.enabled?'Stop Wi-Fi watch':'Start Wi-Fi watch';
  badge.className='muted';
  if(!data.enabled){
    badge.textContent='Off';
    $('wifi-warning').textContent='';
    for(const id of ['wifi-counts','wifi-base','wifi-aps','wifi-sources','wifi-alerts','wifi-window'])clear(id);
    $('wifi-info').textContent='Watch for deauthentication bursts and possible evil twins on your connected Wi-Fi.';
    return;
  }
  const {baseline:base,connected:ap,totals:t,status:s}=data;
  const client=s.client.startsWith('Listening'),radio=s.radio.startsWith('Listening');
  const current=data.alerts.filter(a=>data.history[59][0]-a.time<60);
  badge.textContent=(data.flags||current.length)?'Review activity':(!client&&!radio||!base||!s.cache.startsWith('Reading'))?'Limited coverage':'Monitoring';
  badge.className=(badge.textContent==='Monitoring'?'teal':'gold');
  $('wifi-info').textContent=(ap?ap.ssid+' · '+ap.bssid+' · '+ap.security+' · channel '+ap.channel:'No current association reported')+' · '+(usage.interface||'No interface');
  $('wifi-base').textContent=base?(data.pinned?'Trusted list':'First connection this session')+' · '+base.ssid+' · '+(base.security||'Awaiting trusted AP'):'Waiting for a connected SSID';
  const warn=$('wifi-warning');
  warn.hidden=!data.flags&&!current.length;
  const first=current[0];
  warn.className=first?.severity==='high'?'high':'';
  const text=first?first.title+' — '+first.detail+' ':'';
  const next=text+(data.flags?data.flags+' access point(s) to verify. ':'')+'These signals alone cannot confirm an attack.';
  if(warn.textContent!==next)warn.textContent=next;
  const counts=clear('wifi-counts');
  put(counts,'b','Client events  '+(client?fmt(t.client_deauth||0):'—'),'teal dot');
  if(data.target)put(counts,'b','Radio frames  '+(radio?fmt(t.radio_deauth||0):'—'),'purple dot');
  const n=(t.client_disassoc||0),m=(t.client_disconnect||0);
  $('wifi-window').textContent='Session totals · '+(client?n+' client disassociations · '+m+' other disconnect events':'Client events unavailable')+
    (radio?' · '+(t.radio_disassoc||0)+' radio disassociation frames':'');
  wifiDraw(data);
  const box=clear('wifi-aps');
  if(data.access_points.length){
    const body=makeTable(box,['BSSID','Security','Ch.','Signal']);
    for(const a of data.access_points){
      const row=put(body,'tr');
      const col=cell(row,a.bssid,(a.active?'Connected · ':'')+a.label);
      if(a.flag)col.className='gold';
      cell(row,a.security);cell(row,a.channel||'—');cell(row,a.signal?a.signal+'%':'—');
    }
  }else put(box,'p','No matching cached access points.');
  const sources=clear('wifi-sources');
  label(sources,'Access point cache'+(data.poll?' · read '+clock(data.poll):''),s.cache);
  label(sources,'Kali Wi-Fi events',s.client);
  label(sources,'Optional radio'+(data.target?' · '+data.target:''),s.radio);
  $('wifi-log-title').textContent='Session alerts ('+data.alerts.length+')';
  const log=clear('wifi-alerts');
  if(!data.alerts.length)put(log,'p','No alerts recorded this session. Check source availability above.');
  data.alerts.forEach(a=>{
    const article=put(log,'article');
    put(article,'b',a.title,'gold');put(article,'small',new Date(a.time*1000).toLocaleString());
    put(article,'p',a.detail);
  });
}
$('wifi-switch').onclick=async()=>{
  if(wifiBusy)return;
  wifiBusy=true;
  const btn=$('wifi-switch'), error=$('wifi-error');
  btn.disabled=true;error.hidden=true;
  try{
    const action=usage?.wifi?.enabled?'stop':'start';
    const res=await fetch('/api/wifi/'+action,{method:'POST',headers:{'X-Ghost-View':'1'}});
    if(!res.ok)throw Error(res.status===400?'Select a Wi-Fi interface with -i.':'Request failed ('+res.status+').');
    if(busy){
      const pending=setInterval(()=>{if(!busy){clearInterval(pending);update(true)}},150);
    }else await update(true);
  }catch(err){
    error.hidden=false;error.textContent=err.message;
  }finally{btn.disabled=false;wifiBusy=false}
};

async function read(kind){
  const controller=new AbortController(), timeout=setTimeout(()=>controller.abort(),8000);
  let res;
  try{res=await fetch('/api/'+kind,{headers:{'X-Ghost-View':'1'},cache:'no-store',signal:controller.signal})}finally{clearTimeout(timeout)}
  if(!res.ok)throw Error('HTTP '+res.status);
  return res.json();
}
async function update(force=false){
  if(busy||paused&&!force)return;
  busy=true;
  try{
    let next=inventory;
    if(force||!inventory||Date.now()-stamp>=10000)next=await read('inventory');
    const now=await read('usage'), changed=inventory!==next;
    inventory=next;usage=now;
    clear('initial');$('export').disabled=false;
    if(changed){stamp=Date.now();renderScan()}
    renderGraphs();wifiRender();
    if(changed || (usage.device_status==='observing' && tab==='devices' && !$('table').matches(':focus-within')))renderTable();
    if(selected && changed){
      const i=devices().findIndex(d=>d.ip===selected[0]&&d.mac===selected[1]);
      if(i<0)$('detail').close();else showDevice(i);
    }else renderDevice();
    const notes=[...inventory.warnings,usage.error,usage.device_status.startsWith('stopped')?usage.device_status:''].filter(Boolean);
    $('notice').hidden=!notes.length;$('notice').textContent=notes.join(' ');
    $('connection').className=paused?'':'ok';$('connection').textContent=paused?'Paused':'Updated '+clock(Date.now()/1000);
    $('coverage').textContent='Interface counters cover this Kali interface since dashboard startup. '+(usage.device_status==='off'?'Per-device accounting is off.':'Per-device totals count only visible IPv4 packets for addresses in the report. Wi-Fi clients may see very little peer traffic.')+' Inventory refreshes from saved reports every 10 seconds.';
  }catch(error){
    $('connection').textContent='Disconnected';$('connection').className='';$('notice').hidden=false;
    $('notice').textContent='Dashboard refresh failed. Previous values may be stale. '+error.message;
  }finally{busy=false}
}
$('pause').onclick=()=>{paused=!paused;$('pause').textContent=paused?'Resume':'Pause';$('connection').textContent=paused?'Paused':'Updating';$('connection').className='';if(!paused)update(true)};
$('refresh').onclick=()=>update(true);
$('group').onchange=()=>{if(inventory)groupChart()};
$('query').oninput=$('sort').onchange=()=>{page=0;if(inventory)renderTable()};
$('prev').onclick=()=>{page--;renderTable()};$('next').onclick=()=>{page++;renderTable()};
$('close').onclick=()=>$('detail').close();$('detail').onclose=()=>{selected=null};
$('portlist').onclick=()=>{$('query').value='';changeTab('ports');$('inventory').scrollIntoView({behavior:'smooth'})};
for(const b of $('tabs').children)b.onclick=()=>changeTab(b.dataset.tab);
for(const b of $('ranges').children)b.onclick=()=>{range=Number(b.dataset.seconds);for(const a of $('ranges').children)a.classList.toggle('active',a===b);drawAll()};
$('export').onclick=()=>{
  const link=node('a'),blob=new Blob([JSON.stringify({inventory,usage},null,2)],{type:'application/json'});
  link.href=URL.createObjectURL(blob);link.download='ghost-inventory-'+Date.now()+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
};
window.addEventListener('resize',drawAll);
update(true);setInterval(()=>update(),1500);
