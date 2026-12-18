// Pages uploaded as they are, the whole image (library scans, a PDF, DocScan pages): each becomes
// a JPEG to upload, without the corner-marking step. Runs in the browser.

const MAX_SIDE = 4000; // long side of an uploaded page

function canvasToJpeg(c: HTMLCanvasElement): Promise<Blob> {
  return new Promise((ok, no) => c.toBlob((b) => (b ? ok(b) : no(new Error("JPEG"))), "image/jpeg", 0.92));
}

/** An image file decoded upright: turned by the orientation the camera saved in it (EXIF).
 *  createImageBitmap with imageOrientation "from-image" does that, but older browsers do not
 *  know the value "from-image" and throw a TypeError ("is not a valid enum value of type
 *  ImageOrientation", seen 06.12.2026 on a proofreader's computer). Those browsers still turn an
 *  <img> by its EXIF (the CSS default image-orientation: from-image), so the image is decoded
 *  through an <img> and drawn on a canvas instead. */
export async function uprightBitmap(file: Blob): Promise<ImageBitmap> {
  try {
    return await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch (e) {
    if (!(e instanceof TypeError)) throw e;
  }
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.decoding = "async";
    img.src = url;
    await img.decode();
    const c = document.createElement("canvas");
    c.width = img.naturalWidth; c.height = img.naturalHeight;
    c.getContext("2d")!.drawImage(img, 0, 0);
    return await createImageBitmap(c);
  } finally {
    URL.revokeObjectURL(url);
  }
}

/** The orientation a camera saved in a JPEG (EXIF tag 0x0112): 1 is upright, 2 to 8 need
 *  turning or flipping. Read from the file's own bytes, since browsers no longer give a way to
 *  decode an image without turning it (in Chromium 158, imageOrientation "none" turns it too). */
export async function jpegOrientation(file: Blob): Promise<number> {
  const v = new DataView(await file.slice(0, 128 * 1024).arrayBuffer());
  if (v.byteLength < 4 || v.getUint16(0) !== 0xffd8) return 1;
  let at = 2;
  while (at + 4 <= v.byteLength) {
    const marker = v.getUint16(at), size = v.getUint16(at + 2);
    if (marker === 0xffe1 && at + 10 <= v.byteLength && v.getUint32(at + 4) === 0x45786966) {   // "Exif"
      const tiff = at + 10;
      if (tiff + 8 > v.byteLength) return 1;
      const le = v.getUint16(tiff) === 0x4949;
      const dir = tiff + v.getUint32(tiff + 4, le);
      if (dir + 2 > v.byteLength) return 1;
      const n = v.getUint16(dir, le);
      for (let i = 0; i < n; i++) {
        const e = dir + 2 + i * 12;
        if (e + 10 > v.byteLength) return 1;
        if (v.getUint16(e, le) === 0x0112) return v.getUint16(e + 8, le) || 1;
      }
      return 1;
    }
    if ((marker & 0xff00) !== 0xff00 || marker === 0xffda) return 1;   // image data: no EXIF before it
    at += 2 + size;
  }
  return 1;
}

/** An image file, upright (EXIF applied), as a JPEG no larger than MAX_SIDE. A JPEG that already
 *  fits and is upright is sent as it is, so nothing is lost to re-encoding; one the camera saved
 *  turned is drawn upright and sent without the turn, so the engine (which does not read EXIF)
 *  sees the page as the person does. */
export async function imageToJpeg(file: File): Promise<Blob> {
  const bmp = await uprightBitmap(file);
  const s = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
  if (file.type === "image/jpeg" && s === 1 && (await jpegOrientation(file)) === 1) {
    bmp.close();
    return file;
  }
  const c = document.createElement("canvas");
  c.width = Math.round(bmp.width * s); c.height = Math.round(bmp.height * s);
  c.getContext("2d")!.drawImage(bmp, 0, 0, c.width, c.height);
  bmp.close();
  return canvasToJpeg(c);
}

/** Every page of a PDF, rendered so its long side is about MAX_SIDE (about 300 dpi for A4). */
async function pdfToJpegs(file: File, onPage?: (done: number, total: number) => void): Promise<Blob[]> {
  const pdfjs = await import("pdfjs-dist");
  pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();
  const task = pdfjs.getDocument({ data: new Uint8Array(await file.arrayBuffer()) });
  const doc = await task.promise;
  const out: Blob[] = [];
  try {
    for (let i = 1; i <= doc.numPages; i++) {
      const page = await doc.getPage(i);
      const base = page.getViewport({ scale: 1 });
      const scale = Math.min(MAX_SIDE / Math.max(base.width, base.height), 6);
      const vp = page.getViewport({ scale });
      const c = document.createElement("canvas");
      c.width = Math.round(vp.width); c.height = Math.round(vp.height);
      await page.render({ canvas: c, viewport: vp }).promise;
      out.push(await canvasToJpeg(c));
      page.cleanup();
      onPage?.(i, doc.numPages);
    }
  } finally {
    await task.destroy(); // ends the document and its worker
  }
  return out;
}

/** File names in page order: "2.jpg" before "10.jpg", as libraries number their scans. */
export const byName = (a: File, b: File) => a.name.localeCompare(b.name, "he", { numeric: true, sensitivity: "base" });

/** Files in the order of their names; a PDF expands into its pages. */
export async function readyPages(files: File[], onProgress?: (text: string) => void): Promise<Blob[]> {
  const pages: Blob[] = [];
  for (const [i, f] of [...files].sort(byName).entries()) {
    if (files.length > 1) onProgress?.(`מכין קובץ ${i + 1} מתוך ${files.length}`);
    if (f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf")) {
      pages.push(...(await pdfToJpegs(f, (d, t) => onProgress?.(`פותח את ה-PDF: עמוד ${d} מתוך ${t}`))));
    } else if (f.type.startsWith("image/")) {
      pages.push(await imageToJpeg(f));
    }
  }
  return pages;
}
