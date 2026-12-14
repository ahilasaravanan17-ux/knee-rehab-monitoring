const $=id=>document.getElementById(id);
const cam=$('cam'),ov=$('ov'),ctx=ov.getContext('2d');
const cap=document.createElement('canvas');cap.width=480;cap.height=360;const cc=cap.getContext('2d');
const EDGES=[[5,11],[11,13],[13,15],[6,12],[12,14],[14,16],[11,12],[5,6]];
let cur=null,mode='idle',loopId=0,height=window.HEIGHT,ERR={},lastErr='';
const post=(u,b)=>fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})}).then(r=>r.json());
document.querySelectorAll('.item').forEach(b=>b.onclick=()=>{
 document.querySelectorAll('.item').forEach(x=>x.classList.remove('active'));b.classList.add('active');
 cur=b.dataset;$('title').textContent=cur.name;$('tip').textContent=cur.tip;$('goal').textContent=cur.reps;
 Demo.set({name:cur.name,target:+cur.target,start:+cur.start,metric:cur.metric,tip:cur.tip});
 loadGuidance();startCalib();window.HR&&HR.sync();});
navigator.mediaDevices.getUserMedia({video:{width:640,height:480,frameRate:{ideal:30}}}).then(s=>cam.srcObject=s)
 .catch(()=>notice('Camera permission denied','red'));
function notice(t,l){const n=$('notice');n.textContent=t;n.className='notice '+(l||'')}
$('hsave').onclick=async()=>{const d=await post('/api/height',{height_cm:$('hin').value});
 $('hmsg').textContent=d.ok?'Saved ✔':d.error;if(d.ok){height=d.height;loadGuidance();startCalib()}};
async function loadGuidance(){if(!height)return;
 const g=await fetch('/api/guidance?posture='+(cur?cur.posture:'standing')).then(r=>r.json());if(!g.ok)return;
 $('g1').innerHTML='<b>Camera height:</b> '+g.cam_height;$('g2').innerHTML='<b>Distance:</b> '+g.distance;
 $('g3').innerHTML='<b>Orientation &amp; tilt:</b> '+g.tilt;$('g4').innerHTML='<b>Visibility:</b> '+g.framing;
 $('svgDist').textContent='≈ '+(g.dist_cm/100).toFixed(1)+' m';$('svgH').textContent=g.cam_h_cm+' cm'}
function startCalib(){if(!cur||!height){if(cur)notice('Save your height to begin camera setup','yellow');return}
 mode='calib';$('start').disabled=true;run('calib',++loopId)}
$('start').onclick=async()=>{const d=await post('/api/start',{exercise_id:cur.id});
 if(!d.ok){notice(d.error,'red');return}
 mode='run';ERR={};lastErr='';$('notice').style.display='none';$('start').disabled=true;$('stop').disabled=false;run('run',++loopId);window.HR&&HR.sync()};
$('stop').onclick=async()=>{loopId++;mode='idle';const fin=await post('/api/finish',{errors:ERR});
 $('stop').disabled=true;$('fb').textContent='Session saved ✔';$('notice').style.display='';startCalib();window.HR&&HR.onFinish(fin)};
async function run(kind,id){
 while(id===loopId){
  cc.drawImage(cam,0,0,480,360);
  const blob=await new Promise(r=>cap.toBlob(r,'image/jpeg',0.6));
  const url=kind==='run'?'/api/frame':'/api/calibrate?exercise_id='+cur.id;
  const d=await fetch(url,{method:'POST',body:blob}).then(r=>r.json()).catch(()=>null);
  if(id!==loopId||!d)continue;
  kind==='run'?drawRun(d):drawCalib(d)}}
function errLabel(t){return /^Rep too shallow/.test(t)?'Rep too shallow – target angle not reached':/^Rep too short/.test(t)?'Hold too short – target hold time not reached':t}
function skeleton(d){ov.width=cam.videoWidth||640;ov.height=cam.videoHeight||480;ctx.clearRect(0,0,ov.width,ov.height);
 if(!d.kp)return;const X=i=>d.kp[i][0]*ov.width,Y=i=>d.kp[i][1]*ov.height;
 ctx.strokeStyle='#22c55e';ctx.lineWidth=4;
 EDGES.forEach(([a,b])=>{if(d.conf[a]>.4&&d.conf[b]>.4){ctx.beginPath();ctx.moveTo(X(a),Y(a));ctx.lineTo(X(b),Y(b));ctx.stroke()}});
 [11,12,13,14,15,16].forEach(i=>{if(d.conf[i]>.4){ctx.fillStyle=i<13?'#f59e0b':i<15?'#ef4444':'#3b82f6';ctx.beginPath();ctx.arc(X(i),Y(i),8,0,7);ctx.fill()}});
 ctx.font='bold 22px sans-serif';ctx.fillStyle='#fff';
 for(const[s,k]of[['left',13],['right',14]])if(d.angles&&d.angles[s]!==undefined){ctx.save();ctx.translate(X(k)+12,Y(k));ctx.scale(-1,1);ctx.fillText(Math.round(d.angles[s])+'°',0,0);ctx.restore()}}
function drawCalib(d){skeleton(d);notice(d.message,d.level);
 const m={};(d.checks||[]).forEach(c=>m[c.key]=c);
 document.querySelectorAll('#chk li').forEach(li=>{const c=m[li.dataset.k];li.className=c?c.level:'';if(c)li.title=c.msg});
 if(d.ready&&d.streak>=5)notice('Camera positioning is correct. You can start your exercise.','green');
 $('start').disabled=!(d.ready&&d.streak>=5)}
function drawRun(d){skeleton(d);const fb=$('fb');fb.textContent=d.feedback||'';
 if(!d.found){fb.className='fb bad';return}
 const er=/^(Rep too|Rep not|Keep |Don't |Too deep|Straighten)/.test(d.feedback)?errLabel(d.feedback):'';
 if(er&&er!==lastErr)ERR[er]=(ERR[er]||0)+1;lastErr=er;
 $('ang').textContent=d.current+'°';$('reps').textContent=d.good+' / '+d.reps;
 fb.className='fb '+(d.feedback.startsWith('Perfect')?'ok':/^Rep (too|not)/.test(d.feedback)?'bad':'')}
