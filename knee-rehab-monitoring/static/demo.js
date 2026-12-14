const Demo=(()=>{
const svg=document.getElementById('demo'),ph=document.getElementById('demoPhase');
const STEPS={"Knee Flexion (Heel Slide)":["Sit tall on a chair.","Slowly bend your knee, sliding the foot back.","Bend until the knee shows the target angle.","Hold 2 seconds, then slowly straighten."],
"Mini Squat":["Stand with feet shoulder-width apart.","Bend both knees, push hips back.","Go down only to the target angle.","Stand up slowly. Keep back straight."],
"Straight Leg Raise":["Stand tall, hold a support if needed.","Keep the knee straight.","Lift the leg forward to the target angle.","Lower slowly."],
"Gait Walking":["Walk side-on to the camera.","Swing each leg forward naturally.","Bend the knee a little as the leg swings.","Take slow, even steps."]};
Object.assign(STEPS,{
"Sit to Stand":["Sit at the front of a firm chair, feet flat.","Lean slightly forward, push through your feet.","Stand up until knees are almost straight (≈160°).","Sit down slowly and gently.","Posture: back straight, camera side-on, chair in view."],
"Mini Squats":["Stand feet shoulder-width apart, hold a support.","Bend your knees slowly, sit back.","Go down only to about 120° - never below 90°.","Rise slowly.","Posture: chest up, back straight, heels on the floor."],
"Single Leg Stand":["Stand facing the camera, hold a support.","Lift one foot just off the floor.","Hold steady for the target seconds.","Lower slowly, then switch legs.","Posture: stand tall, hips level, standing knee almost straight."],
"Side Leg Raise":["Stand facing the camera, hold a support.","Keep the knee straight, toes forward.","Lift the leg out to the side to about 30°.","Lower slowly.","Posture: body upright, do not lean sideways."],
"Marching in Place":["Stand tall, side-on to the camera.","Lift one knee up as high as comfortable (hip ≈ 120°).","Lower it, then lift the other knee.","Keep a slow, steady rhythm.","Posture: stand tall, do not lean back."],
"Back Leg Raise":["Stand side-on to the camera, hold a support.","Keep your knee straight.","Move the leg straight back about 20°.","Return slowly.","Posture: body upright, do not lean forward."]});
let ex=null,tm=0,playing=true,last=performance.now();
const L=56,T=62,r=a=>a*Math.PI/180,dir=a=>[Math.sin(r(a)),Math.cos(r(a))],add=(p,q,k)=>[p[0]+k*q[0],p[1]+k*q[1]];
const toe=(A,a)=>[A[0]+20*Math.cos(r(a)),A[1]-20*Math.sin(r(a))],ease=x=>.5-.5*Math.cos(Math.PI*x);
function leg(H,th,f){const K=add(H,dir(th),L),a=th-f,A=add(K,dir(a),L);return{H,K,A,T:toe(A,a)}}
function pose(t,p){const f=Math.max(0,180-ex.target);
 if(ex.kind==='sts'){const f0=180-ex.start,fl=f0+(180-ex.target-f0)*t,s=25*Math.sin(Math.PI*t),A=[110,218],K=add(A,[Math.sin(r(s)),-Math.cos(r(s))],L),H=add(K,[-Math.sin(r(fl-s)),-Math.cos(r(fl-s))],L),ln=(1-t)*10+25*Math.sin(Math.PI*t);
  return{n:{H,K,A,T:[A[0]+20,A[1]]},sh:add(H,[Math.sin(r(ln)),-Math.cos(r(ln))],T),ang:180-fl,at:'K'}}
 if(ex.kind==='side'){const H=[110,106],ph=ex.target*t,d=dir(ph),K=add(H,d,L),A=add(K,d,L),S=[H[0],H[1]+2*L];
  return{n:{H,K,A,T:A},far:{H,K:[H[0],H[1]+L],A:S,T:S},sh:[110,44],ang:ph,at:'H'}}
 if(ex.kind==='back'){const H=[100,106],th=(180-ex.target)*t;return{n:leg(H,-th,0),far:leg(H,0,0),sh:[100,44],ang:180-th,at:'H'}}
 if(ex.kind==='single'){const H=[100,106];return{n:leg(H,50*t,75*t),far:leg(H,0,0),sh:[100,44],ang:0,at:''}}
 if(ex.kind==='march'){const H=[100,106],a=Math.sin(p),X=Math.max(0,a),Y=Math.max(0,-a),th=180-ex.target,la=x=>leg(H,th*x,90*x),U=la(X),D=la(Y);
  return{n:X>=Y?U:D,far:X>=Y?D:U,sh:[100,44],ang:180-th*Math.max(X,Y),at:'H'}}
 if(ex.kind==='flex'){const H=[85,150];return{n:leg(H,90,f*t),sh:[85,88],ang:180-f*t,at:'K'}}
 if(ex.kind==='squat'){const fl=f*t,s=fl/2,A=[100,218],K=add(A,[Math.sin(r(s)),-Math.cos(r(s))],L),H=add(K,[-Math.sin(r(fl-s)),-Math.cos(r(fl-s))],L);
  return{n:{H,K,A,T:[A[0]+20,A[1]]},sh:add(H,[Math.sin(r(fl/2)),-Math.cos(r(fl/2))],T),ang:180-fl,at:'K'}}
 if(ex.kind==='slr'){const H=[100,106],th=f*t;return{n:leg(H,th,0),far:leg(H,0,0),sh:[100,44],ang:180-th,at:'H'}}
 const H=[100,106],a=p,th=n=>25*Math.sin(n),fl=n=>f*Math.max(0,Math.cos(n+.6))**2;
 return{n:leg(H,th(a),fl(a)),far:leg(H,th(a+Math.PI),fl(a+Math.PI)),sh:[100,44],ang:180-fl(a),at:'K'}}
const pl=l=>`${l.H} ${l.K} ${l.A} ${l.T}`;
function fig(P,ghost){const c=ghost?'#94a3b8':'#0f4c81',d=ghost?'stroke-dasharray="7 6"':'',w=ghost?5:9;
 const v=[P.sh[0]-P.n.H[0],P.sh[1]-P.n.H[1]],m=Math.hypot(...v),hd=add(P.sh,[v[0]/m,v[1]/m],20);
 let s=P.far?`<polyline points="${pl(P.far)}" fill="none" stroke="#94a3b8" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>`:'';
 s+=`<polyline points="${P.n.H} ${P.sh}" fill="none" stroke="${c}" stroke-width="${w}" stroke-linecap="round" ${d}/><polyline points="${pl(P.n)}" fill="none" stroke="${c}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round" ${d}/>`;
 if(ghost)return s;
 s+=`<circle cx="${hd[0]}" cy="${hd[1]}" r="15" fill="${c}"/>`;
 const J=[[P.n.H,'#f59e0b','Hip',-14,-10,'end',P.at==='H'],[P.n.K,'#ef4444','Knee',14,6,'start',P.at==='K'],[P.n.A,'#3b82f6','Ankle',14,18,'start',0]];
 for(const[p,col,lb,dx,dy,an,a]of J)s+=`<circle cx="${p[0]}" cy="${p[1]}" r="9" fill="${col}" stroke="#fff" stroke-width="3"/><text x="${p[0]+dx}" y="${p[1]+dy}" text-anchor="${an}" style="font:700 15px sans-serif;paint-order:stroke;stroke:#fff;stroke-width:4px" fill="#1e293b">${lb}${a?' '+Math.round(P.ang)+'°':''}</text>`;
 return s}
function frame(now){const dt=(now-last)/1000;last=now;if(ex){if(playing)tm+=dt;draw()}requestAnimationFrame(frame)}
function draw(){let t,p=0,lab='Walking cycle';
 if(ex.kind==='gait'||ex.kind==='march'){p=tm*2*Math.PI/(ex.kind==='march'?3:2.4);lab=ex.kind==='march'?'Marching cycle':'Walking cycle'}else{const c=tm%6;[t,lab]=c<1?[0,'START position']:c<3?[ease((c-1)/2),'Moving…']:c<4?[1,'END position']:[ease(1-(c-4)/2),'Returning…']}
 ph.textContent=lab;
 let s='<line x1="10" y1="228" x2="230" y2="228" stroke="#64748b" stroke-width="4"/>';
 if(ex.kind==='flex')s+='<path d="M45 100V158H125M48 158V228M122 158V228" stroke="#cbd5e1" stroke-width="6" fill="none"/>';
 if(ex.kind==='sts')s+='<path d="M25 168H85M28 120V168M30 168V228M82 168V228" stroke="#cbd5e1" stroke-width="6" fill="none"/>';
 if(ex.kind!=='gait'&&ex.kind!=='march')s+=fig(pose(1),true);
 svg.innerHTML=s+fig(pose(t,p),false)}
requestAnimationFrame(frame);
return{set(e){const k=/Sit to Stand/i.test(e.name)?'sts':/Single Leg/i.test(e.name)?'single':/Side Leg/i.test(e.name)?'side':/Back Leg/i.test(e.name)?'back':/Marching/i.test(e.name)?'march':/Squat/i.test(e.name)?'squat':/Raise/i.test(e.name)?'slr':/Gait/i.test(e.name)?'gait':'flex';
 ex={...e,kind:k};tm=0;playing=true;document.getElementById('demoName').textContent=e.name;
 document.getElementById('demoTarget').textContent=e.metric==='hold'?`Hold the position for ${e.target} seconds`:`Target ${({abd:'hip abduction',hipext:'hip extension'})[e.metric]||e.metric} angle ≈ ${e.target}° (start ≈ ${e.start}°)`;
 document.getElementById('steps').innerHTML=(STEPS[e.name]||[e.tip]).map(x=>x.startsWith('Posture:')?`<li><b>${x}</b></li>`:`<li>${x}</li>`).join('')},
 play(){playing=true},pause(){playing=false},isPlaying(){return playing},replay(){tm=0;playing=true}}})();
