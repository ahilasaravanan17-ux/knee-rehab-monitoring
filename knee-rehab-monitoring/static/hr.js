(function(){
const g=id=>document.getElementById(id),cv=document.createElement('canvas');cv.width=480;cv.height=360;const cx=cv.getContext('2d');
let busy=false,cancelled=false,st=null,secs=45;
const sleep=ms=>new Promise(r=>setTimeout(r,ms)),bpm=v=>Math.round(v);
const camOK=()=>{const s=cam.srcObject,t=s&&s.getVideoTracks()[0];return !!t&&t.readyState==='live'};
function msg(t,l){const m=g('hrMsg');m.textContent=t||'';m.className='fb'+(l?' '+l:'');m.style.display=t?'':'none'}
function dot(l,t){g('hrDot').className='dot '+l;g('hrStatus').textContent=t}
const camInfo=()=>{const t=cam.srcObject&&cam.srcObject.getVideoTracks()[0];if(!t||t.readyState!=='live')return 'Unavailable';const s=t.getSettings?t.getSettings():{};
 return (t.label||'Camera').slice(0,26)+(s.width?' · '+s.width+'×'+s.height:'')+(s.frameRate?' · '+Math.round(s.frameRate)+' fps':'')};
const lab=q=>q==null?'–':q>=.6?'good':q>=.4?'fair':'poor';
function render(){
 const r=st&&st.row,pre=r&&r.pre.bpm!=null?r.pre:null,post=r&&r.post.bpm!=null?r.post:null;
 g('hrCam').textContent=camInfo();
 g('preVal').textContent=pre?'❤️ '+bpm(pre.bpm)+' BPM':'– BPM';
 g('preSt').textContent=pre?`Status: Measurement Successful · ${pre.label} signal · ${pre.ts.slice(11,16)}`:(r&&r.pre_status==='not_measured'?'Not measured before this session':'Not measured');
 g('postVal').textContent=post?'❤️ '+bpm(post.bpm)+' BPM':'– BPM';
 g('postSt').textContent=post?`Status: Measurement Successful · ${post.label} signal · ${post.ts.slice(11,16)}`:(r&&r.phase==='done'?'Sit comfortably in front of the webcam, then press Measure HR':'Available after you finish an exercise');
 g('hrBig').textContent=post?bpm(post.bpm):pre?bpm(pre.bpm):'--';
 g('preBtn').disabled=busy||!cur||mode==='run';g('postBtn').disabled=busy||!(r&&r.phase==='done');
 const rg=st&&st.range;g('hrRange').textContent=rg&&(rg.min!=null||rg.max!=null)?`Screening range set by physiotherapist: ${rg.min??'–'}–${rg.max??'–'} BPM`:'Screening range not configured by physiotherapist';
 g('hrCmp').hidden=!(pre&&post);
 if(pre&&post){const d=bpm(post.bpm)-bpm(pre.bpm);g('cPre').textContent=bpm(pre.bpm)+' BPM';g('cPost').textContent=bpm(post.bpm)+' BPM';
  g('cDiff').textContent=(d>=0?'+':'')+d+' BPM';const e=Math.round(r.elapsed_s||0);g('cEl').textContent=Math.floor(e/60)+' min '+e%60+' s'}
 const rep=g('hrRep');rep.hidden=!(r&&r.session_id);if(r&&r.session_id)rep.href='/report/'+r.session_id;
 if(!busy){if(r&&r.hold)dot('red','Exercise on hold – awaiting physiotherapist review');
  else if(!camOK())dot('red','Webcam unavailable');else if(!cur)dot('','Select an exercise to begin');else dot('green','Ready to measure');}
}
async function refresh(){try{st=await fetch('/api/hr/status').then(r=>r.json())}catch(e){}render()}
async function measure(stage){
 if(busy)return;msg('');
 if(!camOK()){msg('Webcam unavailable or permission denied. Allow camera access and check the camera.','bad');render();return}
 busy=true;cancelled=false;loopId++;render();
 const s=await post('/api/hr/start',{exercise_id:cur?+cur.id:null,stage});
 if(!s.ok){busy=false;msg(s.message,'bad');render();startCalib();return}
 secs=s.seconds;g('hrPrev').hidden=false;
 const hv=document.querySelector('#hrcard .heart'),demoWas=Demo.isPlaying();hv.style.animationPlayState='paused';Demo.pause();   // moving screen content would light the face and disturb the signalg('hrVid').srcObject=cam.srcObject;dot('yellow','Measuring…');g('hrDiag').textContent='';
 msg('Sit comfortably and remain still. Look at the camera.');
 const sc=document.createElement('canvas');sc.width=320;sc.height=240;const sx=sc.getContext('2d',{willReadFrequently:true});
 let nFrames=0,box=null,boxT=0,boxBusy=false,boxReq=0,batch=[],sendT=performance.now(),lastCT=-1,fail=null;
 const t0=performance.now(),useV='requestVideoFrameCallback' in HTMLVideoElement.prototype;
 const sendBox=()=>{boxBusy=true;sc.toBlob(async b=>{try{const d=await fetch('/api/hr/box',{method:'POST',body:b}).then(r=>r.json());
   if(d.ok===false)fail='interrupted';else{box=d.face?[d.box[0]*320,d.box[1]*240,d.box[2]*320,d.box[3]*240]:null;if(box)boxT=performance.now();
    const fp=nFrames/Math.max(.5,(performance.now()-t0)/1000),low=fp<20&&performance.now()-t0>3000;dot(low&&d.level==='green'?'yellow':d.level==='green'?'green':d.level==='red'?'red':'yellow',low&&d.level==='green'?'Camera at '+Math.round(fp)+' fps – add more light on your face':d.message);g('hrCount').textContent=Math.max(0,Math.ceil(secs-(performance.now()-t0)/1000))+' s left – '+d.message+' · camera '+Math.round(fp)+' fps'}}
   catch(e){fail='interrupted'}boxBusy=false},'image/jpeg',.7)};
 const flush=async()=>{const rows=batch;batch=[];if(!rows.length)return;
  try{const d=await fetch('/api/hr/samples',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({s:rows})}).then(r=>r.json());
   if(d.ok===false)fail='interrupted';else if(d.label)g('hrSig').textContent=d.label}catch(e){fail='interrupted'}};
 await new Promise(resolve=>{
  const tick=(now,meta)=>{
   if(cancelled||fail)return resolve();
   if(!camOK()){fail='webcam_error';return resolve()}
   const el=(performance.now()-t0)/1000;if(el>=secs)return resolve();
   if(useV||cam.currentTime!==lastCT){            // one sample per real camera frame
    lastCT=cam.currentTime;nFrames++;sx.drawImage(cam,0,0,320,240);
    if(!boxBusy&&performance.now()-boxReq>330){boxReq=performance.now();sendBox()}
    const ts=(meta&&(meta.captureTime||meta.presentationTime))||now;let row=[ts,0,0,0,null,null,null,0,0];
    if(box&&performance.now()-boxT<1500){const m=HRROI.sample(sx.getImageData(0,0,320,240).data,320,240,box);
     if(m)row=[ts,...m.rgb,...(m.ref||[null,null,null]),m.luma,1]}
    batch.push(row);g('hrBar').style.width=Math.min(100,el/secs*100)+'%';
    if(performance.now()-sendT>1000){sendT=performance.now();flush()}}
   next()};
  const next=()=>useV?cam.requestVideoFrameCallback(tick):requestAnimationFrame(tick);next()});
 await flush();hv.style.animationPlayState='';if(demoWas)Demo.play();
 let res;
 if(cancelled||fail)res=await post('/api/hr/cancel',{status:fail||'interrupted'});else res=await post('/api/hr/finish');
 g('hrPrev').hidden=true;busy=false;g('hrBar').style.width='0';
 msg(res.message||'Measurement failed. Please try again.',res.ok?(res.screening==='outside'?'bad':'ok'):'bad');
 if(res.ok)g('hrSig').textContent=res.label+' ('+res.quality+')';
 const dg=res.diag;if(dg)g('hrDiag').textContent='Signal details: '+[dg.fps&&dg.fps+' fps',dg.valid_pct!=null&&dg.valid_pct+'% usable frames',dg.q!=null&&'Q '+dg.q+' (needs 0.40, or 0.30 if POS and CHROM agree within 3 BPM)',dg.diff!=null&&'halves differ '+dg.diff+' BPM (max 8)',!res.ok&&'reason: '+res.status,dg.pos_bpm!=null&&'POS '+dg.pos_bpm+' / CHROM '+dg.chrom_bpm+' BPM',dg.ref_bpm!=null&&'room-light peak '+dg.ref_bpm+' BPM (q '+dg.ref_q+')'].filter(Boolean).join(' · ');
 await refresh();startCalib();
}
g('preBtn').onclick=()=>measure('pre');g('postBtn').onclick=()=>measure('post');g('hrCancel').onclick=()=>{cancelled=true};
window.HR={sync:render,async onFinish(fin){await refresh();if(fin&&fin.hr)msg('Exercise complete. You can now measure your post-exercise heart rate.','ok')}};
refresh();setInterval(render,2000);
})();
