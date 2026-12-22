// Record the final lines, including any wrapping and fitting performed by the renderer.
// The visible pixels still come from Canvas. No system font files are read or embedded.
const captured = new WeakMap();
const segmenter = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter() : null;
const hex = n => n.toString(16).padStart(4, '0');

function unicode(cluster) {
  // ToUnicode destinations are UTF-16BE, including surrogate pairs and joined emoji.
  let value = '';
  for (let i = 0; i < cluster.length; i++) value += hex(cluster.charCodeAt(i));
  return value;
}

function record(page, ctx, text, x, y, maxWidth = Infinity) {
  text = String(text);
  if (!text.trim() || !(maxWidth > 0) || !ctx.globalAlpha) return;
  const metrics = ctx.measureText(text);
  if (!metrics.width) return;
  const size = Number(ctx.font.match(/([\d.]+)px\b/)?.[1]) || 10;
  const width = Math.min(maxWidth, metrics.width);
  const fit = width / metrics.width;
  const rtl = ctx.direction === 'rtl';
  const align = ctx.textAlign;
  if (align === 'center') x -= width / 2;
  if (align === 'right' || align === (rtl ? 'start' : 'end')) x -= width;
  // The report sets textBaseline to middle. Older engines lack alphabeticBaseline.
  y -= metrics.alphabeticBaseline ?? (ctx.textBaseline === 'middle' ? -size * .32 : 0);
  const {a,b,c,d,e,f} = ctx.getTransform();
  const matrix = [a*fit, b*fit, c, d, a*x+c*y+e, b*x+d*y+f];
  if (!matrix.every(Number.isFinite)) return;

  // Measure successive prefixes to include kerning. The same character can have
  // different advances in a title, a body line, and a tightly spaced word.
  let run = '', prefix = '', previous = 0;
  for (const item of segmenter ? segmenter.segment(text) : text) {
    const cluster = item.segment ?? item;
    prefix += cluster;
    const end = ctx.measureText(prefix).width;
    const advance = Math.round(1000 * end / size);
    const units = Math.max(0, advance - previous);
    previous = advance;
    const key = units + ':' + cluster;
    let cid = page.codes.get(key);
    if (!cid) {
      cid = hex(page.codes.size + 1);
      page.codes.set(key, cid);
      page.widths.push(units);
      page.mappings.push('<' + cid + '> <' + unicode(cluster) + '>');
    }
    run += cid;
  }
  page.lines.push({matrix, size, run});
}

export function captureText(ctx) {
  if (captured.has(ctx.canvas)) return;
  const page = {lines: [], codes: new Map(), widths: [], mappings: []};
  captured.set(ctx.canvas, page);
  const draw = ctx.fillText.bind(ctx);
  ctx.fillText = (...args) => {
    draw(...args);
    record(page, ctx, ...args);
  };
}

function toUnicode(mappings) {
  const lines = [
    '/CIDInit /ProcSet findresource begin', '12 dict begin', 'begincmap',
    '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def',
    '/CMapName /HandoffDeck-UCS def', '/CMapType 2 def',
    '1 begincodespacerange', '<0000> <ffff>', 'endcodespacerange',
  ];
  for (let i = 0; i < mappings.length; i += 100) {
    const group = mappings.slice(i, i+100);
    lines.push(group.length + ' beginbfchar', ...group, 'endbfchar');
  }
  lines.push('endcmap', 'CMapName currentdict /CMap defineresource pop', 'end', 'end');
  return lines.join('\n');
}

export function pdfText(canvas, scale, dx, dy, object) {
  const page = captured.get(canvas);
  if (!page?.lines.length) return {resources: '', draw: ''};
  const cmap = toUnicode(page.mappings);
  const mapping = object(`<< /Length ${cmap.length} >>\nstream\n${cmap}\nendstream`);
  // Use a standard PDF font name for readers resolving a fallback. The metrics
  // and Unicode map below control the selection, independent of installed fonts.
  const descriptor = object('<< /Type /FontDescriptor /FontName /Helvetica /Flags 4 ',
    '/FontBBox [0 -180 1000 820] /ItalicAngle 0 /Ascent 820 /Descent -180 /CapHeight 700 /StemV 80 >>');
  const cid = object('<< /Type /Font /Subtype /CIDFontType0 /BaseFont /Helvetica ',
    '/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> ',
    `/FontDescriptor ${descriptor} /W [1 [${page.widths.join(' ')}]] >>`);
  const font = object('<< /Type /Font /Subtype /Type0 /BaseFont /Helvetica-Identity-H /Encoding /Identity-H ',
    `/DescendantFonts [${cid}] /ToUnicode ${mapping} >>`);

  // Render mode 3 is invisible. Flip the page y axis and the local font y axis,
  // while retaining the original line's translation, scaling and rotation.
  const lines = ['q BT 3 Tr'];
  for (const {matrix:[a,b,c,d,x,y], size, run} of page.lines) {
    const transform = [a*scale, -b*scale, -c*scale, d*scale, dx+x*scale, dy+(canvas.height-y)*scale];
    lines.push(`/Text ${size} Tf ${transform.map(n=>n.toFixed(6)).join(' ')} Tm <${run}> Tj`);
  }
  lines.push('ET Q');
  return {resources: `/Font << /Text ${font} >>`, draw: '\n' + lines.join('\n')};
}
