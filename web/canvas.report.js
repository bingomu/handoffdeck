import {tr} from './i18n.js';
import {family,paragraph} from './canvas.draw.js';
import {publicUri} from './canvas.files.js';

const ink='#42291e', copper='#993e18', muted='#775641', sage='#526929';
const empty=tr('暂无资料','No data');
function box(ctx,x,y,w,h,color,r=18) {
  ctx.fillStyle=color;
  ctx.beginPath();
  ctx.roundRect(x,y,w,h,r);
  ctx.fill();
}
function line(ctx,text,x,y,width,size,color=ink,weight=650) {
  ctx.fillStyle=color;
  ctx.font=`${weight} ${size}px ${family}`;
  ctx.fillText(text,x,y,width);
}
function copy(ctx,text,x,y,w,h,size,color=ink,weight=500) {
  ctx.fillStyle=color;
  paragraph(ctx,text || empty,x,y,w,h,size,weight,true);
}

export function drawSwot(ctx,cards) {
  cards.forEach((c,i)=>{
    const x=40+i%2*737, y=114+Math.floor(i/2)*452;
    box(ctx,x,y,719,434,c.fill);
    line(ctx,'SWOT'[i],x+30,y+55,60,43,c.shade,800);
    line(ctx,c.heading,x+92,y+55,386,28,c.shade);
    line(ctx,i<2 ? tr('内部','Internal') : tr('外部','External'),x+589,y+55,106,18,c.shade);
    copy(ctx,c.text,x+32,y+98,655,146,26,ink,650);
    box(ctx,x+32,y+257,655,1,c.shade+'45',0);
    line(ctx,tr('下一步验证','Next check'),x+32,y+287,255,18,c.shade);
    copy(ctx,c.next,x+32,y+304,655,77,20);
    box(ctx,x+32,y+396,10,10,c.dot,5);
    line(ctx,c.status,x+54,y+401,615,17,c.shade);
  });
}

// Number sources consistently in the score rows and in the optional appendix.
// There is no URL fetch. An annotation goes only on a vetted source title.
function source(ctx,item,index,x,y,width,height,compact=false) {
  const url=publicUri(item.url);
  const heading='['+(index+1)+']  '+item.title+(url ? '  ↗' : '');
  const h=compact ? height : Math.min(64,height*.38);
  copy(ctx,heading,x,y,width,h,20,url ? copper : ink,660);
  if (url) {
    const scale=ctx.getTransform().a;
    (ctx.canvas.links ||= []).push({x:x*scale,y:y*scale,width:width*scale,height:h*scale,url});
  }
  if (!compact) copy(ctx,item.fact,x,y+h,width,height-h,19,muted);
}
export function drawSources(ctx,sources) {
  const step=900/Math.ceil(sources.length/2);
  sources.forEach((s,i)=>{
    const x=40+737*(i%2), y=114+Math.floor(i/2)*step;
    box(ctx,x,y,719,step-14,'#fbf6ee');
    source(ctx,s,i,x+26,y+14,667,step-42);
  });
}
export function drawMarket(ctx,data,appendix) {
  const study=data.market, m=study?.report;
  if (!m?.factors) {
    box(ctx,40,114,1456,886,'#fcf6ed');
    line(ctx,tr('暂无可用的市场调研','No current market study'),92,491,1300,38);
    copy(ctx,tr('尚无五维评分和可引用的竞品资料。','Ratings and competitive sources are not yet available.'),92,530,1300,100,24,muted);
    return;
  }
  const note=study.status==='queued' ? tr('等待更新','Update requested') : tr('调研判断，分数越高越有利','Research estimates, higher is better');
  box(ctx,40,114,1456,178,'#fff2e3');
  copy(ctx,m.audience,68,128,1400,51,20,copper,620);
  copy(ctx,m.thesis,68,184,1400,96,28,ink,680);
  line(ctx,[study.reviewed,note].filter(Boolean).join('   ·   '),40,339,906,20,muted);
  Object.entries(data.dimensions).forEach(([key,label],i)=>{
    const f=m.factors[key], y=372+i*126;
    box(ctx,40,y,914,116,'#fbf8f3',12);
    line(ctx,label,58,y+31,192,20);
    const score=f?.rating;
    line(ctx,(score ?? '—')+' / 10',255,y+31,90,18,copper);
    box(ctx,58,y+54,266,10,'#eee1cf',5);
    if (score>0) box(ctx,58,y+54,26.6*score,10,score>=7 ? '#84944c' : '#cc6a3d',5);
    line(ctx,(f?.refs || []).map(n=>'['+n+']').join('  '),58,y+89,266,15,muted);
    copy(ctx,f?.why,348,y+6,588,104,19);
  });
  const sources=m.sources || [];
  box(ctx,976,310,520,690,'#faf5eb');
  line(ctx,appendix ? tr('调研来源  ·  详见下页','Sources  ·  details on next page') : tr('竞品与调研来源','Competitors and sources'),1000,349,470,22,copper);
  const step=608/Math.max(sources.length,1);
  sources.forEach((s,i)=>{
    const y=380+i*step;
    box(ctx,1000,y,470,1,'#e4d5c1',0);
    source(ctx,s,i,1000,y+5,470,step-10,appendix);
  });
}
