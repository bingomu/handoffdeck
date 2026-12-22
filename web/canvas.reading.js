import {family,paragraph} from './canvas.draw.js';
import {tr} from './i18n.js';

const ink='#40281c', muted='#745640', red='#a23c1c', moss='#4c6527', rule='#decdb9';
const serif='"Songti SC","STSong","Noto Serif CJK SC",Georgia,'+family;
function label(ctx,text,x,y,w,sz,color=ink,weight=620,type=family) {
  ctx.fillStyle=color;
  ctx.font=`${weight} ${sz}px ${type}`;
  ctx.fillText(String(text),x,y,w);
}
function copy(ctx,text,x,y,w,h,sz,color=ink,weight=500,type=family) {
  ctx.fillStyle=color;
  paragraph(ctx,text || tr('暂无资料','No data'),x,y,w,h,sz,weight,true,type);
}
function rect(ctx,x,y,w,h,color) {
  ctx.fillStyle=color;
  ctx.fillRect(x,y,w,h);
}
const num=n=>String(n).padStart(2,'0');

export function drawMasthead(ctx,data,title,number,total) {
  const first=number===1 && total>1;
  const state=[data.preview && tr('模拟项目','Sample project'),data.stale && tr('待重新复核','Review due'),
    data.date,total>1 && num(number)+' / '+num(total)].filter(Boolean).join('    ·    ');
  ctx.font='550 17px '+family;
  const statusWidth=ctx.measureText(state).width;
  const chapterWidth=first ? 700 : Math.min(530,Math.max(253,title.length*35+32));
  // A folded page mark and a small section rule, shared by the stand-alone plates.
  rect(ctx,40,31,8,43,red);
  rect(ctx,53,43,5,31,'#dc9865');
  copy(ctx,title,75,10,chapterWidth,84,first?30:34,ink,720);
  if (!first) copy(ctx,data.name,chapterWidth+101,13,1350-chapterWidth-statusWidth,80,22,muted,590);
  label(ctx,state,1496-statusWidth,54,statusWidth+1,17,data.stale ? red : muted,550);
  rect(ctx,40,93,1456,1.5,rule);
  rect(ctx,40,93,1456*(number/total),2.5,red);
}

// A fine contour pattern stays clear of the reading column.
function contours(ctx,x,y,w,h) {
  ctx.save();
  ctx.beginPath();ctx.rect(x,y,w,h);ctx.clip();
  for(let i=0;i<21;i++) {
    ctx.beginPath();
    ctx.ellipse(x+w+66,y+h*.75,136+i*18,84+i*12,-.84,0,Math.PI*2);
    ctx.strokeStyle=i%4===0?'#b958274f':'#c7855644';
    ctx.lineWidth=i%4===0?1.9:1.2;
    ctx.stroke();
  }
  ctx.restore();
}

function metrics(ctx,items,y) {
  items.forEach(([name,value,note],i)=>{
    const x=40+492*i;
    if (i) rect(ctx,x-26,y+7,1.4,155,rule);
    label(ctx,name,x,y+21,431,20,muted,600);
    label(ctx,value,x,y+78,431,45,[red,moss,ink][i],730);
    copy(ctx,note,x,y+109,430,63,18,muted);
  });
}

function rows(ctx,items,top,bottom) {
  const step=(bottom-top)/items.length;
  items.forEach(([name,value],i)=>{
    const y=top+step*i;
    rect(ctx,40,y,1456,1.3,rule);
    label(ctx,num(i+1),41,y+step/2,52,26,red,570,serif);
    copy(ctx,name,114,y+6,254,step-12,25,ink,700);
    copy(ctx,value,404,y+10,1084,step-20,23,ink,470);
  });
}

export function drawSummary(ctx,data) {
  const {profile,market,summary,reviewed,focus,targets,stale,test,stop,briefing}=data;
  const metric=profile?.metric, study=market?.report;
  const heading=summary || study?.thesis || tr('尚未复核，以下为现有项目资料。','Review pending. This report uses the available project brief.');
  const stamp=summary ? [stale ? tr('上次复核','Previous review') : tr('项目复核','Review'),reviewed]
    : study ? [tr('市场调研','Market study'),market.reviewed] : [tr('项目概览','Overview')];
  rect(ctx,40,114,1456,303,'#f9e9d2');
  contours(ctx,1100,114,396,303);
  copy(ctx,data.name,75,130,935,99,54,ink,750,serif);
  copy(ctx,heading,76,235,1030,158,32,red,680);
  const stampText=stamp.filter(Boolean).join('   /   ');
  ctx.font='600 18px '+family;
  const width=Math.min(355,ctx.measureText(stampText).width);
  rect(ctx,1459-width-14,141,width+28,40,'#fffcf6');
  label(ctx,stampText,1459-width,161,width,18,muted,600);
  copy(ctx,briefing?.description || profile?.summary || study?.audience,40,425,1454,77,21,muted);
  const cards=[...data.model,...data.swot];
  const count=status=>cards.filter(c=>c.state===status).length;
  const amount=n=>n===null || n===undefined || n==='' ? '—' : n.toLocaleString('en-US');
  const metricValue=metric?.name ? amount(metric.current)+'  /  '+amount(metric.target)+' '+(metric.unit || '') : '—';
  const checked=cards.some(c=>c.state);
  const price=targets.inputs.find(input=>input.key==='price');
  const pricing=price && price.value!=='—' ? '  ·  '+tr('按 '+price.value+' / 单试算','Scenario at '+price.value+' per order') : '';
  const sales=targets.wholeGoal ? tr('完整销售目标','Full sales goal') : tr('销售额缺口','Sales gap');
  metrics(ctx,[
    [tr('北极星指标  ·  当前 / 目标','North star  ·  actual / goal'),metricValue,metric?.name],
    [tr('商业模式与 SWOT 已验证','Verified across model and SWOT'),checked ? count('verified')+'  /  '+cards.length : '—',
      checked ? tr('部分支持 ','Partial evidence ')+count('partial')+'   ·   '+tr('已推翻 ','Refuted ')+count('contradicted') : tr('尚未复核','Not reviewed')],
    !stale && targets.planning && briefing?.metric || [(targets.planning ? tr('原草案','Draft goal') : sales)+pricing,targets.gap,[targets.period,targets.wholeGoal ? tr('目标订单','Total orders') : tr('还需订单','More orders'),targets.orders].filter(Boolean).join('  ')],
  ],511);
  rows(ctx,[
    [tr('优先行动','First action'),!stale && focus || tr('先复核当前项目资料。','Review the current project data first.')],
    [tr('下一步验证','Next experiment'),test],
    [tr('何时调整','When to reconsider'),stop],
  ],700,1012);
}

function comparison(ctx,{chart,rows}) {
  rect(ctx,40,488,506,441,'#faefdd');
  label(ctx,chart.title,70,534,441,23,ink,690);
  const max=Math.max(1,...chart.items.map(([,n])=>n));
  chart.items.forEach(([key,n],i)=>{
    const y=611+105*i;
    const bar=[moss,'#b56126',red][i];
    label(ctx,key,70,y,287,21,ink,520);
    const value=n.toLocaleString('en-US');
    ctx.font='720 30px '+family;
    const width=Math.min(145,ctx.measureText(value).width);
    label(ctx,value,514-width,y,width+1,30,bar,720);
    rect(ctx,70,y+26,444,15,'#eadac5');
    rect(ctx,70,y+26,444*n/max,15,bar);
  });
  rows.forEach(([name,body],i)=>{
    const y=488+147*i;
    rect(ctx,584,y,912,1.3,rule);
    label(ctx,name,584,y+29,900,23,red,690);
    copy(ctx,body,584,y+46,910,94,21,ink,480);
  });
}

export function drawChapter(ctx,chapter) {
  copy(ctx,chapter.headline,40,124,1420,118,38,ink,710,serif);
  rect(ctx,40,268,1456,1.5,rule);
  metrics(ctx,chapter.stats,297);
  if (chapter.chart) comparison(ctx,chapter);
  else rows(ctx,chapter.rows,488,929);
  rect(ctx,40,930,1456,1.5,rule);
  copy(ctx,chapter.source,40,941,1454,64,18,muted);
}
