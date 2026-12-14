// Skin + background colour sampling for rPPG. Runs in the browser on every camera frame (no JPEG loss).
const HRROI=(function(){
const R=[[.30,.70,.05,.22],[.15,.35,.50,.72],[.65,.85,.50,.72]];   // forehead, left cheek, right cheek (fractions of face box)
function mean(d,W,xa,xb,ya,yb,skin){let r=0,g=0,b=0,l=0,n=0;
 for(let y=ya;y<yb;y+=skin?1:2)for(let x=xa;x<xb;x+=skin?1:2){const i=(y*W+x)*4,R_=d[i],G=d[i+1],B=d[i+2],Y=.299*R_+.587*G+.114*B;
  if(skin){const cr=(R_-Y)*.713+128,cb=(B-Y)*.564+128;if(cr<133||cr>173||cb<77||cb>127)continue}
  r+=R_;g+=G;b+=B;l+=Y;n++}
 return n?{rgb:[r/n,g/n,b/n],luma:l/n,n}:null}
function sample(d,W,H,bx){
 let tr=0,tg=0,tb=0,tl=0,n=0;
 for(const[x0,x1,y0,y1]of R){const xa=Math.max(0,Math.floor(bx[0]+x0*bx[2])),xb=Math.min(W,Math.floor(bx[0]+x1*bx[2])),ya=Math.max(0,Math.floor(bx[1]+y0*bx[3])),yb=Math.min(H,Math.floor(bx[1]+y1*bx[3]));
  if(xb-xa<4||yb-ya<4)continue;const m=mean(d,W,xa,xb,ya,yb,true);if(!m)continue;tr+=m.rgb[0]*m.n;tg+=m.rgb[1]*m.n;tb+=m.rgb[2]*m.n;tl+=m.luma*m.n;n+=m.n}
 if(n<150)return null;
 // background reference: biggest strip outside the face (left / right / above)
 const fx=bx[0],fy=bx[1],fw=bx[2],fh=bx[3],c=[[0,Math.floor(fx-.1*fw),Math.max(0,Math.floor(fy+.1*fh)),Math.min(H,Math.floor(fy+.8*fh))],
  [Math.ceil(fx+1.1*fw),W,Math.max(0,Math.floor(fy+.1*fh)),Math.min(H,Math.floor(fy+.8*fh))],[Math.max(0,Math.floor(fx)),Math.min(W,Math.ceil(fx+fw)),0,Math.floor(fy-.05*fh)]];
 let best=null,ba=0;for(const q of c){const a=(q[1]-q[0])*(q[3]-q[2]);if(q[1]-q[0]>=12&&q[3]-q[2]>=12&&a>ba){ba=a;best=q}}
 const bg=best&&mean(d,W,best[0],best[1],best[2],best[3],false);
 return{rgb:[tr/n,tg/n,tb/n],luma:tl/n,ref:bg?bg.rgb:null}}
return{sample}})();
if(typeof module!=='undefined')module.exports=HRROI;
