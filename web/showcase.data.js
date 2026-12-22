// A single fictional case with two comparison points. These fixtures are only
// imported by the stand-alone tour. No instance, directory or auth is needed.
import { tr } from './i18n.js';

const project = tr('山行画册', 'Trailbook');
const price = 49;
function month(start, end, visitors, activated, buyers, refunds, marketing, costs) {
  return {
    start, end, visitors, activated, buyers, currency:'CNY',
    gross:buyers * price, refunds:refunds * price, marketing, costs,
    source:tr('模拟 · 按月去重，核心操作为首次生成画册', 'Demo · unique users per month, activation = first album'),
  };
}

export const periods = [
  month('2026-11-01','2026-11-30',12000,3000,180,6,2700,1260),
  month('2026-10-01','2026-10-31',9000,1800,144,4,1850,1120),
  month('2026-09-01','2026-09-30',5000,900,54,2,2100,720),
];
const pulse = {
  sources:[{ provider:'search_console', state:'synced' }],
  signals:[['2026-11-30',4800,192],['2026-11-29',5200,156],['2026-11-28',4950,99]]
    .map(([date,impressions,clicks])=>({provider:'search_console',date,metrics:{impressions,clicks}})),
};

const nameTag = tr('体验', 'Experience'), saleTag = tr('转化', 'Conversion'), channelTag = tr('渠道', 'Acquisition');
export const notes = [
  [nameTag, '#eeb440', tr('第一次导入照片时，给一份可直接翻看的样册。','Show a browsable sample album on first import.')],
  [nameTag, '#eb9278', tr('拖动照片可以换页，但用户总在找「排序」按钮。','People look for a sort button even though pages can be rearranged by dragging.')],
  [saleTag, '#93beab', tr('导出前展示高清样张，试试能否提高付费率。','Try an HD preview before export to test purchase conversion.')],
  [saleTag, '#91b0df', tr('说清楚 49 元买断包含什么，尤其是水印和分辨率。','Explain what the CNY 49 license covers, especially watermarks and resolution.')],
  [channelTag, '#bd9ad3', tr('为「徒步照片排版」做一期图文教程，引导搜索访客试用。','Publish a tutorial on hiking photo layouts to convert search traffic.')],
  [channelTag, '#eb9cab', tr('邀请户外社群共创两套线路封面，比较试用人数。','Test trial starts with two covers designed alongside a hiking club.')],
].map(([tag,color,body],i)=>({ id:'note'+i, tags:[tag], color, body, kind:'idea' }));

export const states = {
  done: tr('已通过','Done'), manual: tr('等你拍板','Your call'),
  waiting: tr('等前置','Waiting'), ready: tr('可推进','Ready'),
};
export const owners = { human:tr('你','You'), ai:'AI' };
export const tasks = [
  [tr('核对付费前的操作路径','Review the purchase flow'),'done','ai',[],0,4],
  [tr('确认高清试看的范围','Approve the HD preview limit'),'manual','human',[1],2,3],
  [tr('为首页增加高清样张','Add an HD sample to the homepage'),'waiting','ai',[2],0,1],
  [tr('在导出页解释买断权益','Explain the license at export'),'waiting','ai',[2],0,1],
  [tr('对比改版前后的购买率','Compare conversion before and after'),'waiting','ai',[3,4],0,0],
].map(([title,state,owner,requires,unlocks,total],i)=>({
  id:'step'+(i+1),project,order:i+1,title,state,status:state,owner,
  requires:requires.map(n=>({id:'step'+n,state:n===1?'done':n===2?'manual':'waiting'})),
  impact:{unlocks,total},
}));

const profile = {
  summary:tr('为徒步爱好者自动排版旅行照片的 Mac 应用。','A Mac app that turns hiking photos into travel albums.'),
  mission:tr('让每一趟远行都能装订成册。','Make a book out of every adventure.'),
  vision:tr('回家十分钟，带走一本旅行画册。','A printed memory in ten minutes.'),
  metric:{name:tr('每月首次生成画册','Monthly first album creators'),current:3000,target:4000,unit:tr('人','people')},
  okrs:[{
    objective:tr('让更多试用者看清付费价值','Clarify the value of an upgrade'),
    results:[{title:tr('付费人数 / 首次生成画册人数','Buyers / first album creators'),current:6,target:8,unit:'%'}],
  }],
  business:{
    channels:tr('官网 · Mac 买断版','Website · Mac lifetime license'),currency:'CNY',price:String(price),
    period:tr('2026 年 11 月','November 2026'),target:10000,current:periods[0].gross,cost:4500,
    milestones:[{when:'2026-12-07',goal:tr('发布高清试看','Ship HD previews')}],
  },
};
export const sample = {
  instance:'sample-album',project,profile,kind:'desktop',available:true,investment:{score:88},
  pulse,states,tasks,notes,
  journey:{ periods,steps:{
    idea:{evidence:tr('旅行照片太多，挑选和排版费时。','Selecting and arranging photos takes too long.')},
    validate:{evidence:tr('11 月 180 人购买。','180 buyers in November.')},
    build:{evidence:tr('支持离线排版和打印导出。','Supports offline layouts and print exports.')},
    pay:{state:'blocked',evidence:tr('付费人数占激活人数的比例从 8% 降到 6%。','Buyers per activation fell from 8% to 6%.'),
      action:tasks[1].title},
  }},
  canvasDraft:{entries:{
    value:tr('按徒步路线自动分章，回家当晚就能把相册发给同行的朋友。','Turn a trail into a chaptered album to share on the way home.'),
    customers:tr('一次拍几百张照片，回家却没时间排版的徒步爱好者。','Hikers with hundreds of photos and no time to design pages.'),
    channels:tr('在路线攻略里附一份可翻看的实拍样册。','Embed a sample album in a trail guide.'),
    relationships:tr('保存上一次版式，让下一趟旅行有个起点。','Reuse a layout on the next trip.'),
    activities:tr('让第一次导入到预览成册只需要一次选择。','Get from import to a preview in one choice.'),
    resources:tr('离线排版引擎、路线识别与打印模板。','Offline layout engine, trail detection and print templates.'),
    partners:tr('请徒步俱乐部共同试用路线模板，找印厂核对成册色差。','Pilot templates with hiking clubs and check color with printers.'),
    costs:tr('推广费、退款和模板维护是重点支出。','Promotion, refunds and template maintenance.'),
    revenue:tr('免费试排，一次支付 ¥49 解锁高清导出。','Free layouts, ¥49 once for HD export.'),
    strengths:tr('有路线就能分章，离线也能编辑照片。','Automatic chapters and offline editing.'),
    weaknesses:tr('生成画册后付费的比例从 8% 降至 6%。','Payment after activation fell from 8% to 6%.'),
    opportunities:tr('增加高清试看，让用户在付款前确认画质。','Show export quality with a preview before payment.'),
    threats:tr('系统相册能免费分享，轻度用户可能无需打印。','Free sharing may be enough for casual users.'),
  }},
  canvasReview:{
    revision:1,reviewed:'2026-11-30',engine:'demo',stale:false,
    summary:tr('11 月首次成册人数增加了 1,200 人，但成册后的付费率从 8% 降到了 6%。','November brought 1,200 more first-time creators, but their purchase rate fell from 8% to 6%.'),
    focus:tr('保持 ¥49 买断价，先查清用户看过样张后是否更愿意付费。','Keep the ¥49 price and test whether a sample makes people more willing to buy.'),
    confirm:tr('是否允许用户在付款前放大试看自己画册的 1 页，整本高清导出仍需付费？','Allow a one-page HD preview of the user’s own album while keeping full export paid?'),
    test:tr('将首次成册用户随机分成两组，仅一组可高清试看。比较 7 天内的付费率，目标是试看组达到 8% 且高于对照组。','Randomly offer the HD preview to half of first-time creators. Aim for at least 8% paid within seven days and a higher rate than the control.'),
    stop:tr('如果试看组付费率没有提高，先访谈未购买用户。若有提高但低于 8%，继续观察，暂不加推广费。','If the preview brings no lift, interview non-buyers. If it helps but falls short of 8%, keep measuring before spending more on ads.'),
    reason:tr('模拟账本已有 180 笔成交，成册后付费率下滑，优先改善购买体验。','The demo ledger shows 180 sales. Falling conversion after album creation makes the purchase experience a priority.'),
    delta:3,verified:6,total:13,
    scenarios:{
      currency:'CNY',prices:['39','49','59'],
      note:tr('11 月销售额距目标还差 ¥1,180。按 ¥49 须再售 25 单。换价试算沿用访客付费率 1.5%，尚未测量调价对需求的影响。','November sales missed the goal by ¥1,180. At ¥49 that takes 25 more orders. Price scenarios hold visitor conversion at 1.5%. Demand at other prices is untested.'),
    },
    entries:{
      value:{
        status:'partial',
        text:tr('沿路线自动分章，帮徒步者在回家当晚分享整本画册。','Turn a hike into chapters and share an album the same evening.'),
        evidence:tr('11 月有 3,000 人生成首本画册。排版功能已可用，尚未记录从导入照片到分享用了多久。','In November 3,000 people created a first album. Layout works, but time from import to sharing is unknown.'),
        next:tr('比较沿路线自动分章和手动排版的首次分享用时。','Compare time to first share for trail-based and manual layouts.'),
      },
      customers:{
        status:'partial',
        text:tr('先服务拍了大量照片、没时间排版的徒步爱好者。','Start with hikers who have hundreds of photos and little time.'),
        evidence:tr('11 月模拟访谈中，12 位试用者有 8 位说整理徒步照片要花一小时以上。还不清楚这类人在买家中占多少。','In 12 demo interviews, eight trial users spent over an hour sorting hiking photos. Their share of buyers is unknown.'),
        next:tr('按旅行类型比较首次成册后的购买比例。','Compare purchase rates by trip type after first album creation.'),
      },
      channels:{
        status:'partial',
        text:tr('从搜索吸引访客到官网，让他们先翻看路线样册。','Bring search visitors to a browsable trail album.'),
        evidence:tr('11 月 30 日搜索展示 4,800 次、点击 192 次，点击率 4%。暂时无法把这些点击与成册或购买匹配。','On Nov 30, 4,800 impressions yielded 192 clicks (4%). Clicks are not yet linked to albums or purchases.'),
        next:tr('比较路线攻略和普通首页带来的试排率。','Compare album creation rates for guide and homepage traffic.'),
      },
      relationships:{
        status:'unknown',
        text:tr('保留本次版式，下一趟旅行可以直接套用。','Reuse this trip’s layout on the next hike.'),
        evidence:tr('现有漏斗只记录首次成册，无法识别上个月的用户是否再次排版。','The funnel tracks first albums only. It cannot identify returning creators.'),
        next:tr('观察首次成册后 30 天内复用版式的人数占比。','Measure layout reuse within 30 days of the first album.'),
      },
      activities:{
        status:'contradicted',
        text:tr('原本预计试排率上升会带动成册后的付费率提高。','We expected higher album creation rates to lift purchase rates among creators.'),
        evidence:tr('10 月到 11 月，访客成册率从 20% 升至 25%，成册后付费率却从 144/1,800 降至 180/3,000。两步走势相反。','From October to November, album creation rose from 20% to 25% of visitors. Purchases fell from 144 of 1,800 creators to 180 of 3,000.'),
        next:tr('把成册和购买分开评估，先比较有无高清试看的购买率。','Track the two steps separately. Test the effect of an HD preview on purchases.'),
      },
      resources:{
        status:'verified',
        text:tr('本地排版引擎可离线成册并导出打印文件。','Local layout and print export work offline.'),
        evidence:tr('模拟交付记录已核对断网导入、路线分章和打印文件导出。','The demo release checklist covers offline import, trail chapters and print export.'),
        next:tr('用长路线和大图库复查导出耗时。','Check export times for long trails and large libraries.'),
      },
      partners:{
        status:'unknown',
        text:tr('请徒步俱乐部试用路线封面，与印厂核对样书色差。','Pilot covers with hiking clubs and check printed colors with a print shop.'),
        evidence:tr('创意白板有两套封面的共创提议，尚无俱乐部试用反馈或印厂打样记录。','The idea board proposes two co-designed covers. Club feedback and print proofs are still missing.'),
        next:tr('先用同一条路线的两款封面比较试排意愿。','Compare two covers for the same trail and measure trial starts.'),
      },
      costs:{
        status:'verified',
        text:tr('11 月扣除退款、推广和其他已记成本后余 ¥4,566。','November left ¥4,566 after refunds, marketing and recorded costs.'),
        evidence:tr('模拟账本中，销售额 ¥8,820，6 单退款共 ¥294，推广 ¥2,700，其他成本 ¥1,260。','The demo ledger records ¥8,820 gross, six refunds totaling ¥294, ¥2,700 marketing and ¥1,260 other costs.'),
        next:tr('计入高清试看的新增成本，比较两组每位成册用户带来的结余。','Include preview costs and compare proceeds per creator across groups.'),
      },
      revenue:{
        status:'verified',
        text:tr('¥49 买断高清导出，11 月 180 单，完成销售目标的 88.2%。','The ¥49 HD license sold 180 times in November, reaching 88.2% of the sales goal.'),
        evidence:tr('模拟账本记录 180 × ¥49 = ¥8,820，销售目标为 ¥10,000，均按退款前金额比较。','The demo ledger shows 180 × ¥49 = ¥8,820 against a ¥10,000 goal. Both figures use gross sales before refunds.'),
        next:tr('若 3,000 人中有 8% 购买，预计成交 240 单，销售额 ¥11,760。','At 8% of 3,000 creators, 240 orders would yield ¥11,760 gross.'),
      },
      strengths:{
        status:'verified',
        text:tr('原图留在 Mac 上也能按路线排版，无需上传整套照片。','Build trail layouts on a Mac without uploading originals.'),
        evidence:tr('模拟交付记录确认本地排版可离线完成。竞品对照中的在线印册店需要上传原图。','The demo release confirms offline layouts. The sample online print shop requires uploads.'),
        next:tr('观察强调离线排版是否有助于完成首本画册。','Check whether highlighting offline editing increases first albums.'),
      },
      weaknesses:{
        status:'verified',
        text:tr('11 月每 100 位首次成册用户只有 6 位购买，低于 8 位的目标。','Six in 100 November creators bought a license, below the target of eight.'),
        evidence:tr('11 月有 180 位买家和 3,000 位首次成册用户。付费率为 6%，比 10 月低 2 个百分点，原因仍待验证。','November had 180 buyers among 3,000 first-time creators. Conversion fell two points to 6%. The cause is still open.'),
        next:tr('分别观察预览、查看价格和付款三步的流失。','Check drop-off at preview, pricing and payment separately.'),
      },
      opportunities:{
        status:'partial',
        text:tr('付款前看清自己照片的导出效果，可能让更多人愿意买单。','Previewing their own photos at export quality could win more buyers.'),
        evidence:tr('模拟访谈中，6 位未购买者有 4 位担心打印清晰度。还没有提供高清试看后的对照数据。','Four of six non-buyers in the demo interviews worried about print quality. The preview has yet to be tested.'),
        next:tr('仅开放单页试看，保持买断价格和付费权益不变。','Offer one preview page at the same price and license terms.'),
      },
      threats:{
        status:'verified',
        text:tr('只想给同行朋友发照片的人，已有免费的系统相册可选。','Built-in galleries already offer free sharing for casual users.'),
        evidence:tr('模拟竞品对照确认系统相册支持时间归类和免费分享，打印仍需手动排版。尚未测量它带走了多少订单。','The demo gallery sorts by date and shares for free. Print layouts are manual. Lost sales are unknown.'),
        next:tr('分别询问仅分享和计划打印的人为何放弃购买。','Compare reasons for leaving among people who share and those who print.'),
      },
    },
  },
  market:{status:'ready',reviewed:'2026-11-30',report:{
    sources:[
      {title:tr('模拟竞品 · 系统相册','Demo · default gallery'),fact:tr('按时间归类，免费分享，打印排版需要手动完成。','Free timeline sharing, manual print layout.')},
      {title:tr('模拟竞品 · 在线印册店','Demo · online print shop'),fact:tr('模板丰富，需上传原图，按印刷册数收费。','Many templates, uploads required, priced per print.')},
      {title:tr('模拟经营记录 · 11 月','Demo ledger · November'),fact:tr('12,000 名访客，3,000 人生成，180 人付费。','12,000 visitors, 3,000 albums created, 180 buyers.')},
      {title:tr('模拟访谈 · 11 月','Demo interviews · November'),fact:tr('12 位试用者中，8 位整理照片超过一小时。6 位未购买者中，4 位担心打印清晰度。','Eight of 12 trial users spent over an hour sorting photos. Four of six non-buyers questioned print quality.')},
    ],
    factors:{
      size:{rating:6,why:tr('徒步摄影是窄场景，向其他旅行人群扩展的空间待测。','Expansion beyond hiking is unproven.'),refs:[1,2]},
      demand:{rating:8,why:tr('每四位访客有一位生成了画册。访谈提示整理照片费时，样本量仍小。','One in four visitors made an album. A small interview sample suggests sorting photos takes time.'),refs:[3,4]},
      edge:{rating:7,why:tr('自动分章比手动排版快，离线导出免去上传原图。','Automatic chapters save layout time. Offline export avoids uploads.'),refs:[1,2]},
      money:{rating:6,why:tr('已有人付款，高清试看能否打消画质顾虑还需要实验。','Sales exist. Test whether HD previews resolve concerns about print quality.'),refs:[3,4]},
      cost:{rating:7,why:tr('离线排版节省云端成本，推广费用仍需控制。','Offline rendering saves server costs. Monitor acquisition spend.'),refs:[3]},
    },
    audience:tr('经常徒步的摄影爱好者','Hiking photographers'),
    thesis:tr('以路线自动分章，省去从空白模板排版的时间。','Unlike blank templates, chapters follow the trail automatically.'),
    test:tr('比较试看前后的付款比例。','Compare paid conversion before and after the preview.'),
    stop:tr('若试看无改善，先访谈未购买用户。','If conversion is flat, interview non-buyers.'),
  }},
};

function benchmark(instance,project,score,gross,costs) {
  return {instance,project,available:true,investment:{score},
    pulse:{signals:[{date:'2026-11-30'}]},
    journey:{periods:[{currency:'CNY',start:'2026-09-01',end:'2026-11-30',gross,refunds:0,marketing:850,costs}]}};
}
export const projects = [
  sample,
  benchmark('sample-map',tr('营地地图','Camp Map'),64,11280,5190),
  benchmark('sample-wind',tr('风声录音','Wind Tapes'),40,4800,4600),
];
export const reports = projects.map(({instance},i)=>({instance,market:{score:[82,59,65][i]}}));
export const effort = Object.fromEntries(projects.map(({instance},i)=>[instance,[136,68,211][i]*3600]));
export const plan = {
  items:projects.map(({instance,project},i)=>({instance,project,owner:'human',hours:[.5,.75,.25][i],
    title:[tasks[1].title,tr('审阅新营地清单','Review the campsite list'),tr('核对音乐授权范围','Check the music license')][i]})),
  brief:projects.map(({instance,project,investment},i)=>({instance,project,score:investment.score,
    decision:i===0?tasks[1]:null,
    alert:i===0?{title:tr('检查付费入口','Check the purchase flow'),reason:tr('11 月激活后付费占比下降 2 个百分点','November buyers per activation fell by 2 percentage points')}:null})),
};

const nodes = [
  ['app',tr('应用入口','App'),0,'TrailbookApp',1],
  ['editor',tr('相册编辑','Editor'),1,'PageView',5],
  ['preview',tr('高清试看','HD preview'),1,'PreviewView',3],
  ['layout',tr('自动排版','Layout'),2,'BookLayout',4],
  ['license',tr('授权校验','License'),2,'Receipt',2],
  ['print',tr('打印导出','Print'),2,'Export',3],
  ['images',tr('图像处理','Image processing'),3,'ImageTools',4],
  ['store',tr('本地图库','Local library'),4,'PhotoStore',2],
  ['pay',tr('支付接口','Payment API'),5,'LicenseAPI',1],
].map(([id,name,layer,example,count])=>({id,name,layer,count,languages:['Swift'],examples:[example+'.swift']}));
const links = [['app','editor'],['app','preview'],['app','license'],['editor','layout'],['preview','layout'],
  ['preview','license'],['preview','print'],['layout','images'],['print','images'],['images','store'],['license','pay']]
  .map(([src,dst])=>({src,dst,count:1,kind:dst==='pay'?'signal':'import'}));
export const architecture = {nodes,links,files:nodes.filter(n=>n.layer<4).reduce((a,n)=>a+n.count,0)};
