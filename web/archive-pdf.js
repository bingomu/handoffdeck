import {family,wrap} from './canvas.draw.js';
import {captureText,saveReportFile} from './canvas.files.js';

const width=850, height=1216, margin=42, span=width-2*margin, scale=2;
const ink='#43281e', copper='#a84119', olive='#536521', muted='#735542', rule='#eadcd0';
const font=(size,weight)=>`${weight} ${size}px ${family}`;
const number=n=>String(n).padStart(2,'0');

function box(ctx,x,y,w,h,color,r=0) {
  ctx.fillStyle=color;
  ctx.beginPath();
  ctx.roundRect(x,y,w,h,r);
  ctx.fill();
}
function write(ctx,text,x,y,w,size,color=ink,weight=500) {
  ctx.fillStyle=color;
  ctx.font=font(size,weight);
  ctx.fillText(text,x,y,w);
}
function short(ctx,text,w,size,weight) {
  ctx.font=font(size,weight);
  const line=String(text).replace(/\s+/g,' ');
  if (ctx.measureText(line).width<=w) return line;
  return wrap(ctx,line,w-ctx.measureText('…').width)[0]+'…';
}
function jump(ctx,page,x,y,w,h) {
  ctx.canvas.links.push({page,x:x*scale,y:y*scale,width:w*scale,height:h*scale});
}

export async function archivePDF({project,instance,rows,confirmed,english}) {
  const tr=(zh,en)=>english?en:zh;
  if (!rows.length) throw new Error(tr('尚未选择记录','No records selected'));
  const title=tr('创作档案','Creation log');
  const status=confirmed?tr('已确认自述','Confirmed statements'):tr('待核对草稿','Drafts for review');
  const privacy=confirmed ? tr('仅附来源定位。分享前请核对自述及编号。','References only. Review statements and IDs before sharing.')
    : tr('内含原文摘录，仅供本人核对。','Includes private excerpts for your review only.');
  const limitation=tr('本机记录仅供佐证，不能证明作者身份、权属或可信时间。','Local records cannot establish authorship, ownership or trusted timestamps.');
  const categories={'创意':tr('创意','Idea'),'需求':tr('需求','Requirement'),'修改意见':tr('修改意见','Feedback'),
    '决策':tr('决策','Decision'),'待归属':tr('归属待核','Attribution pending')};
  const labels={user:tr('用户发言','User message'),assistant:tr('AI 回复','AI response'),
    note:tr('项目笔记','Project note'),git:tr('Git 提交','Git commit')};
  const now=new Date();
  const exported=now.toISOString();
  const day=[now.getFullYear(),number(now.getMonth()+1),number(now.getDate())].join('-');
  const corrections=new Map(rows.filter(r=>r.corrects).map(r=>[r.corrects,r.seq]));
  const links=row=>(confirmed?row.links:row.evidence)||[];
  const measure=document.createElement('canvas').getContext('2d');
  function lines(text,size=16,weight=480,color=ink,w=606) {
    if (!text) return [];
    measure.font=font(size,weight);
    return wrap(measure,String(text).replace(/\r\n?/g,'\n'),w)
      .map(value=>({value,size,weight,color,h:Math.ceil(size*1.55)}));
  }
  // Only include known locator fields. Never pull raw evidence into a statement.
  function source(item) {
    const chat=item.segment && item.id===item.segment+':'+item.line;
    const locator=chat?tr('分段与行号','Segment & line')+'  '+item.id:item.id;
    const info=[item.at,locator,item.version && 'v'+item.version].filter(Boolean);
    measure.font=font(13,460);
    const loc=measure.measureText(info.join('  ·  ')).width<=606 ? info.join('  ·  ') : info.join('\n');
    const meta=[loc];
    if (item.thread && item.thread!==item.segment) meta.push(tr('对话','Thread')+'  '+item.thread);
    if (item.segment && !chat) meta.push(tr('分段','Segment')+'  '+item.segment);
    if (item.line && !chat) meta.push(tr('行号','Line')+'  '+item.line);
    if (item.hash) meta.push('SHA-256  '+item.hash);
    return [...(confirmed?[]:lines(item.text,15)),...lines(meta.join('\n'),13,460,muted)];
  }
  function sections(row,kind) {
    const draft=kind==='待归属'&&!confirmed;
    const blocks=[];
    function add(label,body,color,bg) {
      if (body.length) blocks.push({label,body,color,bg,h:body.reduce((h,line)=>h+line.h,24)});
    }
    add(draft?categories[kind]:tr('人类贡献','Human input'),lines(row.human),copper,'#fff1e6');
    add(tr('AI 辅助','AI assistance'),lines(row.ai),olive,'#f1f4e5');
    add(tr('对应成果','Output'),lines(row.artifact),muted,'#faf6f1');
    add(confirmed?tr('核对与取舍','Review'):tr('核对要点','Check'),lines(row.review),ink,'#fff7dc');
    links(row).forEach(item=>add(labels[item.type],source(item),muted,'#faf6f1'));
    if (confirmed) {
      const ref=row.ref;
      const meta=[row.saved+'  ·  '+row.channel,'SHA-256  '+row.checksum];
      if (row.head) meta.push('Git HEAD  '+row.head);
      if (ref) meta.push(tr('关联修订','Revision')+`  #${ref.seq}  ·  ${ref.id}  ·  v${ref.version}`,'SHA-256  '+ref.checksum);
      if (row.commits?.length) meta.push(tr('引用编号的提交','Referencing commits')+'  '+row.commits.join('\n'));
      add(tr('保存记录','Saved record'),lines(meta.join('\n'),13,460,muted),muted,'#f6f0ec');
    }
    return blocks;
  }

  // Paginate using measured lines. Keep short entries and sources together.
  const firstCount=13, nextCount=22;
  const contents=rows.length>1?1+Math.ceil(Math.max(0,rows.length-firstCount)/nextCount):0;
  const pages=[], entries=[];
  let y;
  function newPage() {
    pages.push([]);
    y=90;
  }
  newPage();
  const bottom=1100;
  rows.forEach((row,index)=>{
    const kind=confirmed?row.category:row.kind;
    const group=categories[kind]||tr('自述','Statement');
    const id=confirmed?'#'+row.seq:number(index+1);
    const date=row.date||row.saved?.slice(0,10)||'';
    const info=[id,date,group];
    if (row.corrects) info.push(tr('更正 #','Corrects #')+row.corrects);
    if (corrections.has(row.seq)) info.push(tr('已更正，见 #','Superseded by #')+corrections.get(row.seq));
    const head=lines(row.title,23,700,ink,span);
    const headHeight=44+head.length*36;
    const blocks=sections(row,kind);
    const total=blocks.reduce((n,block)=>n+block.h,headHeight);
    if (y>90 && y+total>bottom) newPage();
    entries.push({id,date,title:row.title,page:contents+pages.length-1});
    function begin(continuation) {
      if (continuation) newPage();
      const copy=continuation ? [short(measure,row.title,span,20,680)] : head.map(l=>l.value);
      const label=info.join('    /    ')+(continuation?tr('    ·    续','    ·    Continued'):'');
      const start=y;
      pages.at(-1).push(ctx=>{
        write(ctx,label,margin,start+10,span,15,copper,650);
        copy.forEach((line,i)=>write(ctx,line,margin,start+49+i*36,span,continuation?20:23,ink,700));
      });
      y+=44+copy.length*36;
    }
    begin(false);
    for (const block of blocks) {
      let offset=0;
      while (offset<block.body.length) {
        if (!offset && y+block.h>bottom && block.h<=bottom-90-80 && y>90+headHeight) begin(true);
        const start=y;
        let room=bottom-y-24;
        const part=[];
        while (offset<block.body.length && room>=block.body[offset].h) {
          room-=block.body[offset].h;
          part.push(block.body[offset++]);
        }
        const h=bottom-start-room;
        if (part.length) pages.at(-1).push(ctx=>{
          box(ctx,margin,start,span,h-5,block.bg,9);
          write(ctx,block.label,margin+15,start+22,107,14,block.color,660);
          let top=start+9;
          for (const line of part) {
            write(ctx,line.value,margin+137,top+line.h/2,610,line.size,line.color,line.weight);
            top+=line.h;
          }
        });
        y+=h;
        if (offset<block.body.length) begin(true);
      }
    }
    y+=25;
  });

  function indexPage(ctx,page) {
    const start=page?firstCount+(page-1)*nextCount:0;
    const subset=entries.slice(start,start+(page?nextCount:firstCount));
    if (!page) {
      box(ctx,margin,88,span,310,'#fff0df',20);
      const name=short(ctx,project,span-64,26,630);
      write(ctx,name,margin+30,136,span-64,26,copper,630);
      write(ctx,title,margin+28,207,span-64,58,ink,760);
      write(ctx,status,margin+30,268,span-64,20,copper,640);
      const counts=[ [rows.length,tr('收录条目','Entries')], [rows.reduce((n,r)=>n+links(r).length,0),tr('来源引用','References')],
        [confirmed?corrections.size:rows.filter(r=>r.kind==='待归属').length,confirmed?tr('更正记录','Corrections'):tr('归属待核','Unattributed')] ];
      counts.forEach(([value,label],i)=>{
        const x=margin+30+230*i;
        box(ctx,x,307,205,64,'#fffaf3',12);
        write(ctx,value,x+14,339,73,29,ink,700);
        write(ctx,label,x+92,339,105,15,muted,580);
      });
    }
    let top=page?104:445;
    write(ctx,tr('档案目录','Contents'),margin,top,320,21,ink,700);
    write(ctx,tr('点击条目跳转到正文','Select an entry to jump to its page'),margin+354,top,272,14,muted);
    write(ctx,tr('页码','Page'),width-margin-47,top,47,14,muted);
    top+=26;
    for (const item of subset) {
      box(ctx,margin,top,span,1,rule);
      write(ctx,item.id,margin,top+21,55,15,copper,650);
      write(ctx,item.date,margin+69,top+21,96,15,muted);
      const line=short(ctx,item.title,522,16,560);
      write(ctx,line,margin+180,top+21,522,16,ink,560);
      write(ctx,number(item.page+1),width-margin-47,top+21,46,16,copper,690);
      jump(ctx,item.page,margin,top,span,42);
      top+=42;
    }
    if (page+1<contents) {
      write(ctx,tr('下一页目录 →','More entries →'),margin,top+28,190,15,copper,640);
      jump(ctx,page+1,margin,top+9,190,38);
    }
  }
  const count=contents+pages.length;
  function render(page) {
    const canvas=document.createElement('canvas');
    canvas.width=width*scale;
    canvas.height=height*scale;
    canvas.links=[];
    const ctx=canvas.getContext('2d');
    ctx.scale(scale,scale);
    ctx.textBaseline='middle';
    captureText(ctx);
    box(ctx,0,0,width,height,'#fffdf9');
    box(ctx,margin,34,6,22,copper,3);
    write(ctx,tr('接力板  /  创作档案','HandoffDeck  /  Log'),margin+16,45,162,16,copper,740);
    write(ctx,short(ctx,project,367,16,630),margin+198,45,367,16,ink,630);
    write(ctx,status,width-margin-183,45,183,15,confirmed?olive:copper,620);
    box(ctx,margin,70,span,1,rule);
    if (page<contents) indexPage(ctx,page);
    else pages[page-contents].forEach(draw=>draw(ctx));
    box(ctx,margin,1115,span,1,rule);
    write(ctx,privacy,margin,1136,602,14,copper,570);
    write(ctx,limitation,margin,1158,602,13,muted);
    write(ctx,`${exported}    ·    HandoffDeck    /    ${instance}`,margin,1182,602,12,muted);
    if (contents && page) {
      write(ctx,tr('返回目录','Contents'),width-margin-105,1138,105,14,copper,620);
      jump(ctx,0,width-margin-115,1122,115,34);
    }
    write(ctx,`${number(page+1)}  /  ${number(count)}`,width-margin-105,1174,105,18,ink,670);
    return canvas;
  }
  const filename=[Array.from(project).slice(0,12).join(''),title,status,day].join('-');
  await saveReportFile(Array.from({length:count},(_,index)=>()=>render(index)),filename,{portrait:true});
}
