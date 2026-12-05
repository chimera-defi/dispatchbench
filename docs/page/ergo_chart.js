// Ergo page scatter: axes picked from the select boxes, every model labelled, the dashed line joins the rows nothing beats on both axes. Data: #ergo-chart (table rows with a main-ladder price; Devin and Inkling are not plotted).
(function(){
var el=document.getElementById("ergo-plot"),raw=document.getElementById("ergo-chart");if(!el||!raw)return;
var pts=JSON.parse(raw.textContent),NS="http://www.w3.org/2000/svg",css=getComputedStyle(document.documentElement);
var AX={usd:{n:"list-price-equivalent $ per task (square-root scale)",f:function(p){return p.usd},t:function(v){return v?"$"+v.toFixed(v<0.01?3:2):"$0"},sq:1},
 med:{n:"median seconds",f:function(p){return p.med},t:function(v){return String(Math.round(v))}},
 pass:{n:"pass rate, main ladder",f:function(p){return p.pass},t:function(v){return Math.round(v*100)+"%"}}};
var FAM={opus:"--data-claude",sonnet:"--data-sonnet",haiku:"--data-haiku",ergo:"--accent",neon:"--gemini",argon:"--gemini",devinflash:"--devin",sol:"--data-sol",terra:"--data-codex",astra:"--data-codex"};
var xs=document.getElementById("ergo-x"),ys=document.getElementById("ergo-y");
Object.keys(AX).forEach(function(k){[xs,ys].forEach(function(s){var o=document.createElement("option");o.value=k;o.textContent=AX[k].n.replace(" (square-root scale)","").replace("list-price-equivalent $","list-price $");s.appendChild(o)})});
xs.value="usd";ys.value="pass";
function mk(t,a,p){var e=document.createElementNS(NS,t);for(var k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e}
function nice(lo,hi,n){var st=(hi-lo)/n,m=Math.pow(10,Math.floor(Math.log(st)/Math.LN10)),r=st/m,s=(r>5?10:r>2?5:r>1?2:1)*m,o=[];for(var v=Math.ceil(lo/s)*s;v<=hi+1e-9;v+=s)o.push(+v.toFixed(6));return o}
var svg,lastWidth=0;
function draw(width){
 if(!width)return;
 lastWidth=width;
 var W=Math.max(300,width),H=W<520?380:440,m={l:W<520?44:58,r:16,t:26,b:46},iw=W-m.l-m.r,ih=H-m.t-m.b;
 // Keep the sized SVG in the layout while rebuilding its contents, so later anchors don't move.
 if(!svg)svg=mk("svg",{},el);
 svg.setAttribute("viewBox","0 0 "+W+" "+H);svg.setAttribute("width",W);svg.setAttribute("height",H);
 svg.textContent="";
 var ax=AX[xs.value],ay=AX[ys.value];
 function dom(a){var v=pts.map(a.f),lo=Math.min.apply(0,v),hi=Math.max.apply(0,v),pad=(hi-lo)*.08||1;
  if(a===AX.usd)return[0,hi*1.06];if(a===AX.pass)return[Math.floor((lo-.02)*20)/20,Math.min(1.04,hi+.03)];return[Math.max(0,lo-pad),hi+pad]}
 var dx=dom(ax),dy=dom(ay);
 function sc(a,d,v,len,flip){var t=a.sq?Math.sqrt(v/d[1]):(v-d[0])/(d[1]-d[0]);return flip?len-t*len:t*len}
 function X(p){return m.l+sc(ax,dx,ax.f(p),iw)}function Y(p){return m.t+sc(ay,dy,ay.f(p),ih,1)}
 function ticks(a,d,len,horiz){var tv=a.sq?[0,.01,.02,.05,.1,.2].filter(function(v){return v<=d[1]}):nice(d[0],d[1],horiz?5:6);
  var last=-99;tv.forEach(function(v){var q=sc(a,d,v,len,!horiz);if(horiz){if(q-last<44)return;last=q}
   if(horiz){mk("line",{x1:m.l+q,x2:m.l+q,y1:m.t,y2:m.t+ih,class:"ergo-grid"},svg);mk("text",{x:m.l+q,y:m.t+ih+16,"text-anchor":"middle",class:"tick"},svg).textContent=a.t(v)}
   else{mk("line",{x1:m.l,x2:m.l+iw,y1:m.t+q,y2:m.t+q,class:"ergo-grid"},svg);mk("text",{x:m.l-6,y:m.t+q+4,"text-anchor":"end",class:"tick"},svg).textContent=a.t(v)}})}
 ticks(ax,dx,iw,1);ticks(ay,dy,ih,0);
 mk("rect",{x:m.l,y:m.t,width:iw,height:ih,class:"ax"},svg);
 mk("text",{x:m.l+iw/2,y:H-6,"text-anchor":"middle",class:"axt"},svg).textContent=ax.n;
 var yt=mk("text",{transform:"translate(12,"+(m.t+ih/2)+") rotate(-90)","text-anchor":"middle",class:"axt"},svg);yt.textContent=ay.n;
 var boxes=[],em=function(p){return p.role!==""};
 var order=pts.slice().sort(function(a,b){return em(b)-em(a)}); // emphasised rows pick label spots first
 var lab={};order.forEach(function(p){
  var t=mk("text",{class:"nm"+(em(p)?" em":"")},svg);t.textContent=W<520?p.short.replace(' Fast',''):p.short;var w=t.getComputedTextLength(),h=14,x=X(p),y=Y(p),r=em(p)?9:6,best=null;
  var opts=[[r+4,4,"start"],[-r-4,4,"end"],[0,-r-6,"middle"],[0,r+15,"middle"],[r+4,-r-2,"start"],[-r-4,-r-2,"end"],[r+4,r+12,"start"],[-r-4,r+12,"end"],[0,-r-20,"middle"],[0,r+29,"middle"],[r+4,-r-16,"start"],[-r-4,-r-16,"end"],[r+4,r+26,"start"],[-r-4,r+26,"end"]];
  for(var i=0;i<opts.length&&!best;i++){var o=opts[i],bx=x+o[0]-(o[2]==="end"?w:o[2]==="middle"?w/2:0),by=y+o[1]-h+3,b={x:bx,y:by,w:w,h:h};
   if(bx<m.l+2||bx+w>W-2||by<0||by+h>H-4)continue;
   if(boxes.some(function(q){return b.x<q.x+q.w&&q.x<b.x+b.w&&b.y<q.y+q.h&&q.y<b.y+b.h}))continue;
   if(pts.some(function(q){var qx=X(q),qy=Y(q);var g=7;return qx>b.x-g&&qx<b.x+b.w+g&&qy>b.y-g&&qy<b.y+b.h+g&&q!==p}))continue;best=[o,b]}
  if(!best){var o2=opts[0],bs=1e9;opts.forEach(function(o){var bx=Math.max(m.l+2,Math.min(W-2-w,x+o[0]-(o[2]==="end"?w:o[2]==="middle"?w/2:0))),b={x:bx,y:y+o[1]-h+3,w:w,h:h},sc2=boxes.filter(function(q){return b.x<q.x+q.w&&q.x<b.x+b.w&&b.y<q.y+q.h&&q.y<b.y+b.h}).length;if(sc2<bs){bs=sc2;o2=o;best=[[bx-x+(o[2]==="end"?w:o[2]==="middle"?w/2:0),o[1],o[2]],b]}})}
  boxes.push(best[1]);t.setAttribute("x",x+best[0][0]);t.setAttribute("y",y+best[0][1]);t.setAttribute("text-anchor",best[0][2]);lab[p.name]=t});
 if(xs.value!==ys.value){var G={pass:1,usd:-1,med:-1},kx=xs.value,ky=ys.value,el2=pts.filter(function(p){return p.elig}),
  gd=function(p,k){return G[k]*AX[k].f(p)},dm=function(a,b){return gd(a,kx)>=gd(b,kx)&&gd(a,ky)>=gd(b,ky)&&(gd(a,kx)>gd(b,kx)||gd(a,ky)>gd(b,ky))},
  fr=el2.filter(function(p){return !el2.some(function(q){return dm(q,p)})}).sort(function(a,b){return X(a)-X(b)});
  if(fr.length>1)mk("polyline",{points:fr.map(function(p){return X(p)+","+Y(p)}).join(" "),class:"front"},svg)}
 pts.forEach(function(p){var x=X(p),y=Y(p),c="var("+(FAM[p.family]||"--muted")+")",g=mk("g",{},svg);
  mk("title",{},g).textContent=p.name+": pass "+Math.round(p.pass*100)+"%, median "+p.med+" s, "+p.usd_label+" per task";
  if(p.role==="ergo")mk("path",{d:"M"+x+" "+(y-10)+"L"+(x+10)+" "+y+"L"+x+" "+(y+10)+"L"+(x-10)+" "+y+"Z",fill:"none",stroke:c,"stroke-width":3},g);
  else mk("circle",{cx:x,cy:y,r:em(p)?7:5.5,fill:c,stroke:"var(--panel)","stroke-width":1.5},g);})}
var key=document.getElementById("ergo-key");
[["Claude","--data-claude"],["Codex","--data-codex"],["Ergo","--accent"],["Gemini","--gemini"]].forEach(function(k){var s=document.createElement("span"),i=document.createElement("i");i.style.background="var("+k[1]+")";s.appendChild(i);s.appendChild(document.createTextNode(k[0]));key.appendChild(s)});
xs.onchange=ys.onchange=function(){draw(el.clientWidth)};
// Opening any disclosure can dispatch resize, even when this plot hasn't changed size.
var rt;window.addEventListener("resize",function(){clearTimeout(rt);rt=setTimeout(function(){
 var width=el.clientWidth;if(width!==lastWidth)draw(width)
},120)});draw(el.clientWidth);
})();
