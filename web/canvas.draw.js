export const family = 'system-ui, "PingFang SC", "Microsoft YaHei", sans-serif';
const segmenter = typeof Intl.Segmenter==='function' ? new Intl.Segmenter() : null;
function graphemes(text) {
  return segmenter ? Array.from(segmenter.segment(text), s=>s.segment) : Array.from(text);
}

// Keep words together when possible, but also handle long URLs and emoji.
export function wrap(ctx, text, width) {
  const lines=[];
  let line='';
  const tokens=/\n|\p{Sc}?[\p{Script=Latin}\d]+(?:['’.,-][\p{Script=Latin}\d]+)*[%％]?[，。！：；、？）》.,;:!?]?|\p{Sc}|[^\n\p{Sc}\p{Script=Latin}\d]+/gu;
  for (const part of text.match(tokens) || []) {
    if (part==='\n') {
      if (line) lines.push(line);
      line='';
      continue;
    }
    const words=/^[\p{Sc}\p{Script=Latin}\d]/u.test(part) && ctx.measureText(part).width<=width;
    for (const token of words ? [part] : graphemes(part)) {
      if (line && ctx.measureText(line+token).width>width) {
        const chars=graphemes(line);
        const move=chars.length>1 && !/[\d%％]$/.test(line) && /^[，。！：；、？）》,.!?]/.test(token) ? chars.pop() : '';
        lines.push(chars.join('').trimEnd());
        line=move;
      }
      if (line || token.trim()) line+=token;
    }
  }
  if (line) lines.push(line);
  return lines;
}

export function paragraph(ctx, text, x, y, width, height, maxSize, weight, center=false, type=family) {
  const content=text.trim().replace(/[^\S\n]+/g,' ').replace(/\s*\n\s*/g,'\n');
  let lines, spacing;
  for (let size=maxSize; size>=3; size--) {
    ctx.font=`${weight} ${size}px ${type}`;
    // In very long lists, keep the words but let surplus hard breaks reflow.
    const copy=size<14 ? content.replaceAll('\n',' ') : content;
    lines=wrap(ctx,copy,width-2);
    spacing=size*1.5;
    if (lines.length*spacing<=height) break;
  }
  if (center) y+=(height-spacing*lines.length)/2;
  // Avoid leaving a single CJK character on the final line of a short claim.
  if (!content.includes('\n') && lines.length>1 && lines.length<=7 &&
      ctx.measureText(lines.at(-1)).width<width*.38) {
    const balanced=wrap(ctx,content,width*.91);
    if (balanced.length===lines.length) lines=balanced;
  }
  lines.forEach((line,i)=>ctx.fillText(line,x,y+(i+0.5)*spacing,width));
}
