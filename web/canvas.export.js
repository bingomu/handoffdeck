import {tr} from './i18n.js';
import {captureText,saveCanvasFile,saveReportFile} from './canvas.files.js';
import {drawTargetsPage} from './targets.export.js';
import {drawMasthead,drawSummary,drawChapter} from './canvas.reading.js';
import {drawMarket,drawSources,drawSwot} from './canvas.report.js';

import {family,paragraph} from './canvas.draw.js';

const blocks = {
  partners:[0,0,1,2], activities:[1,0], resources:[1,1],
  value:[2,0,1,2], relationships:[3,0], channels:[3,1], customers:[4,0,1,2],
  costs:[0,2,2.5], revenue:[2.5,2,2.5],
};

function drawBlock(ctx, cell) {
  const [col,row,cols=1,rows=1]=blocks[cell.layout || cell.key];
  const gap=14, step=(1536-80+gap)/5;
  const x=40+step*col, y=114+320*row, width=cols*step-gap;
  const height=row===2 ? 246 : rows*320-gap;
  ctx.save();
  ctx.translate(x,y);
  ctx.beginPath();
  ctx.roundRect(0,0,width,height,19);
  ctx.fillStyle=cell.fill;
  ctx.fill();
  ctx.strokeStyle=cell.shade+'33';
  ctx.lineWidth=1;
  ctx.stroke();
  ctx.strokeStyle=cell.shade;
  ctx.save();
  ctx.translate(22,22);
  ctx.lineCap='round';
  ctx.lineJoin='round';
  ctx.lineWidth=1.8;
  ctx.stroke(new Path2D(cell.path));
  ctx.restore();
  ctx.fillStyle=cell.shade;
  ctx.font='700 21px '+family;
  ctx.fillText(cell.heading,56,34,width-78);
  ctx.fillStyle='#352922';
  const prominent=rows===2;
  const yText=prominent ? 87 : 66;
  paragraph(ctx,cell.text,23,yText,width-46,height-yText-60,prominent?25:21,prominent?600:500);
  ctx.fillStyle=cell.dot;
  ctx.beginPath();
  ctx.arc(28,height-31,5,0,Math.PI*2);
  ctx.fill();
  ctx.fillStyle=cell.shade;
  ctx.font='600 15px '+family;
  ctx.fillText(cell.status,42,height-31,width-64);
  ctx.restore();
}

// One fixed page size for every tool, independent of the screen and scroll position.
function page(data, title, paint, number, total, format) {
  const canvas=document.createElement('canvas');
  canvas.width=3840;
  canvas.height=2600;
  const ctx=canvas.getContext('2d',{alpha:false,willReadFrequently:format==='pdf'});
  if (format==='pdf') captureText(ctx);
  ctx.scale(2.5,2.5);
  ctx.fillStyle='#fffcf6';
  ctx.fillRect(0,0,1536,1040);
  ctx.textBaseline='middle';
  drawMasthead(ctx,data,title,number,total);
  paint(ctx);
  return canvas;
}

export async function exportAnalysis(data,format,all) {
  data.date=new Date().toLocaleDateString('sv-SE');
  const reportTitle=tr('项目商业分析报告','Business analysis report');
  const pages=[];
  const add=(title,paint)=>pages.push([title,paint]);
  const include=key=>all || data.tool===key;
  if (all) {
    add(reportTitle,ctx=>drawSummary(ctx,data));
    for (const chapter of data.briefing?.chapters || []) {
      add(chapter.title,ctx=>drawChapter(ctx,chapter));
    }
  }
  if (include('model')) add(data.titles.model,ctx=>data.model.forEach(cell=>drawBlock(ctx,cell)));
  if (include('lean')) add(data.titles.lean,ctx=>data.lean.forEach(cell=>drawBlock(ctx,cell)));
  if (include('swot')) add(data.titles.swot,ctx=>drawSwot(ctx,data.swot));
  if (include('market')) {
    const sources=data.market?.report?.sources || [];
    const appendix=all && sources.length>4;
    add(data.titles.market,ctx=>drawMarket(ctx,data,appendix));
    if (appendix) add(tr('竞品与调研来源','Competitors and sources'),ctx=>drawSources(ctx,sources));
  }
  if (include('targets')) add(data.titles.targets,ctx=>drawTargetsPage(ctx,data.targets));
  const render=pages.map(([title,paint],i)=>()=>page(data,title,paint,i+1,pages.length,format));
  const name=Array.from(data.name).slice(0,26).join('');
  const filename=name+' - '+(all ? reportTitle : data.titles[data.tool])+' - '+data.date;
  if (all) return saveReportFile(render,filename);
  const canvas=render[0]();
  try {
    await saveCanvasFile(canvas,format,filename);
  } finally {
    canvas.width=canvas.height=0;
  }
}
