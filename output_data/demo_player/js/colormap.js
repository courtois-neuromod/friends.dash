// Diverging cold-hot colormap for brainspriteParcels. Pure; DOM only through the `doc` argument.

// n entries [r, g, b, a] (0-255) from min (index 0) to max (index n-1): cyan-blue for negative,
// near-black at 0, red-yellow for positive (nilearn cold_hot style). Alpha is 255 everywhere:
// canvases premultiply alpha, which would destroy the RGB that brainsprite matches on; hide small
// values with the overlay threshold instead.
export function coldHot(n = 256) {
  const out = [];
  const mid = (n - 1) / 2;
  for (let k = 0; k < n; k++) {
    const x = (k - mid) / mid; // -1 .. 1
    const a = Math.min(1, Math.abs(x));
    let r, g, b;
    if (x >= 0) { // black -> red -> yellow
      r = Math.min(1, a * 2);
      g = Math.max(0, a * 2 - 1);
      b = 0;
    } else { // black -> blue -> cyan
      r = 0;
      g = Math.max(0, a * 2 - 1);
      b = Math.min(1, a * 2);
    }
    out.push([Math.round(r * 255), Math.round(g * 255), Math.round(b * 255), 255]);
  }
  return out;
}

// n x 1 canvas (left = min, row 0), as read by brainsprite's colorMap: pass
// {img: canvas, min, max} as the `colorMap` of an overlay.
export function colormapCanvas(doc, n = 256) {
  const canvas = doc.createElement("canvas");
  canvas.width = n;
  canvas.height = 1;
  const ctx = canvas.getContext("2d");
  const img = ctx.createImageData(n, 1);
  coldHot(n).forEach((c, k) => img.data.set(c, k * 4));
  ctx.putImageData(img, 0, 0);
  return canvas;
}
