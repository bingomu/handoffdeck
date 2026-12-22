import {captureText, pdfText} from './canvas.text.js';
export {captureText};

// Keep the original pixels. No font, image or project data leaves this browser.
function downloadName(title, format) {
  const clean = String(title ?? '').normalize('NFC')
    .replace(/[<>:"/\\|?*\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]+/g, '-')
    .replace(/^[\s.]+/, '');
  // Leave room for the extension even when every character takes four UTF-8 bytes.
  let name = Array.from(clean).slice(0, 60).join('').replace(/[\s.]+$/, '') || 'HandoffDeck';
  if (/^(con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[1-9¹²³]) *(?:\.|$)/i.test(name)) name = '_' + name;
  return name + '.' + format;
}

function encode(canvas, mime) {
  return new Promise((resolve, reject) => {
    canvas.toBlob(blob => {
      if (blob?.size && blob.type === mime) resolve(blob);
      else reject(new Error('Canvas encoding failed'));
    }, mime, 0.98);
  });
}

async function pdfImage(canvas) {
  if (typeof CompressionStream === 'undefined') {
    return {data: await encode(canvas, 'image/jpeg'), filter: 'DCTDecode'};
  }
  // Deflate small RGB strips to keep text lossless without allocating another full-size bitmap.
  const {width, height} = canvas;
  const context = canvas.getContext('2d');
  let y = 0;
  const pixels = new ReadableStream({
    pull(controller) {
      const rows = Math.min(64, height - y);
      const {data} = context.getImageData(0, y, width, rows);
      let end = 0;
      for (let i = 0; i < data.length; i += 4) {
        data[end++] = data[i];
        data[end++] = data[i + 1];
        data[end++] = data[i + 2];
      }
      controller.enqueue(new Uint8Array(data.buffer, data.byteOffset, end));
      y += rows;
      if (y === height) controller.close();
    },
  });
  const stream = pixels.pipeThrough(new CompressionStream('deflate'));
  return {data: await new Response(stream).blob(), filter: 'FlateDecode'};
}

export function publicUri(value) {
  try {
    const url = new URL(value);
    if (url.protocol !== 'https:' || url.username || url.password || url.port) return '';
    // Only link to domain names. Do not resolve them or contact the source during export.
    if (!/^(?:[a-z0-9-]+\.)+[a-z][a-z0-9-]+$/.test(url.hostname) ||
        /\.(?:localhost|local|internal|lan|home|test|invalid|onion|arpa)$/.test(url.hostname)) return '';
    const fragment = new URLSearchParams(url.hash.slice(1));
    for (const key of [...url.searchParams.keys(), ...fragment.keys()]) {
      if (/(?:token|password|secret|signature|credential|api[-_]?key|^auth$|^sig$|^key$)/i.test(key)) return '';
    }
    return url.href;
  } catch {
    return '';
  }
}

function pdfLinks(canvas, scale, dx, dy, object, kids) {
  if (!Array.isArray(canvas.links)) return '';
  const refs = [];
  for (const link of canvas.links) {
    const {x, y, width, height, url} = link || {};
    if (![x, y, width, height].every(Number.isFinite)) continue;
    const left = Math.max(0, x), right = Math.min(canvas.width, x + width);
    const top = Math.max(0, y), bottom = Math.min(canvas.height, y + height);
    const uri = publicUri(url).replace(/[\\()]/g, '\\$&');
    const dest = Number.isInteger(link.page) && kids[link.page];
    if ((!dest && !uri) || left >= right || top >= bottom) continue;
    // Canvas pixels start at the top left, whereas PDF points start at the bottom left.
    const rect = [dx + left * scale, dy + (canvas.height - bottom) * scale,
      dx + right * scale, dy + (canvas.height - top) * scale].map(n => n.toFixed(3)).join(' ');
    refs.push(object(`<< /Type /Annot /Subtype /Link /Rect [${rect}] /Border [0 0 0] `,
      dest ? `/Dest [${dest} /Fit] >>` : `/A << /S /URI /URI (${uri}) >> >>`));
  }
  return refs.length ? `/Annots [${refs.join(' ')}]` : '';
}

async function buildPdf(pages, release, {portrait=false}={}) {
  if (!pages.length) throw new Error('Empty report');
  const [pageW,pageH] = portrait ? [595.28,841.89] : [841.89,595.28];
  const margin = 12; // A4, points
  const header = new Blob(['%PDF-1.4\n%', new Uint8Array([226, 227, 207, 211]), '\n']);
  const parts = [header];
  function put(id, ...body) {
    parts[id] = new Blob([id + ' 0 obj\n', ...body, '\nendobj\n']);
    return id + ' 0 R';
  }
  const object = (...body) => put(parts.length, ...body);
  object('<< /Type /Catalog /Pages 2 0 R >>');
  parts.push(null); // Fill the page tree after the variable number of link objects is known.
  // Reserve page references up front for internal links, including forward jumps.
  const first = parts.length;
  const kids = pages.map((_,i) => (first+i) + ' 0 R');
  parts.length += pages.length;
  for (const [i,render] of pages.entries()) {
    const canvas = render();
    try {
      const {width, height} = canvas;
      if (!width || !height) throw new Error('Empty canvas');
      const {data, filter} = await pdfImage(canvas);
      const scale = Math.min((pageW - 2 * margin) / width, (pageH - 2 * margin) / height);
      const w = width * scale, h = height * scale;
      const dx = (pageW - w) / 2, dy = (pageH - h) / 2;
      const matrix = [w, 0, 0, h, dx, dy].map(n => n.toFixed(3)).join(' ');
      const text = pdfText(canvas, scale, dx, dy, object);
      const draw = `q 1 g 0 0 ${pageW} ${pageH} re f ${matrix} cm /Board Do Q` + text.draw;
      const image = object(`<< /Type /XObject /Subtype /Image /Width ${width} /Height ${height}`,
        ` /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /${filter} /Length ${data.size} >>\nstream\n`,
        data, '\nendstream');
      const content = object(`<< /Length ${draw.length} >>\nstream\n${draw}\nendstream`);
      const links = pdfLinks(canvas, scale, dx, dy, object, kids);
      put(first+i, `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pageW} ${pageH}] `,
        `/Resources << /XObject << /Board ${image} >> ${text.resources} >> /Contents ${content} ${links} >>`);
    } finally {
      // The report owns each temporary bitmap. Single-page callers keep their original canvas.
      if (release && canvas) canvas.width = canvas.height = 0;
    }
  }
  parts[2] = new Blob([`2 0 obj\n<< /Type /Pages /Kids [${kids.join(' ')}] /Count ${kids.length} >>\nendobj\n`]);

  // Measure byte offsets on Blobs so binary image data never becomes a string.
  let offset = header.size;
  let xref = '0000000000 65535 f \n';
  for (let i = 1; i < parts.length; i++) {
    xref += String(offset).padStart(10, '0') + ' 00000 n \n';
    offset += parts[i].size;
  }
  const count = parts.length;
  parts.push(`xref\n0 ${count}\n${xref}trailer\n<< /Size ${count} /Root 1 0 R >>\nstartxref\n${offset}\n%%EOF\n`);
  return new Blob(parts, {type: 'application/pdf'});
}

export async function saveReportFile(pages, filename, options) {
  download(await buildPdf(pages, true, options), 'pdf', filename);
}

export async function saveCanvasFile(canvas, format, filename) {
  if (!canvas.width || !canvas.height) throw new Error('Empty canvas');
  if (format !== 'png' && format !== 'pdf') throw new Error('Unsupported export format');
  const file = format === 'png' ? await encode(canvas, 'image/png') : await buildPdf([() => canvas], false);
  download(file, format, filename);
}

function download(file, format, filename) {
  const link = document.createElement('a');
  link.hidden = true;
  link.download = downloadName(filename, format);
  link.href = URL.createObjectURL(file);
  try {
    document.body.append(link);
    link.click();
  } finally {
    link.remove();
    // WebKit may start reading the URL after the click handler returns.
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  }
}
