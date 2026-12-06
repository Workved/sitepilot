// Turns the chosen file into a small, upright, centre-cropped square JPEG
// before upload, so a 10 MB phone photo goes up as ~60 KB. The server
// re-encodes it again (and strips metadata), so this is only about speed.
export const MAX_PHOTO_BYTES = 15 * 1024 * 1024;
const SIZE = 512;

export async function squarePhoto(file) {
  if (!file?.type?.startsWith("image/")) throw new Error("Choose an image file (JPG, PNG or WebP).");
  if (file.size > MAX_PHOTO_BYTES) throw new Error("That photo is too large. Choose one under 15 MB.");
  let bitmap;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    throw new Error("That photo couldn't be opened. Try a JPG or PNG.");
  }
  const side = Math.min(bitmap.width, bitmap.height);
  const canvas = document.createElement("canvas");
  canvas.width = SIZE;
  canvas.height = SIZE;
  const context = canvas.getContext("2d");
  context.fillStyle = "#ffffff"; // transparent PNGs get a white background
  context.fillRect(0, 0, SIZE, SIZE);
  context.drawImage(bitmap, (bitmap.width - side) / 2, (bitmap.height - side) / 2, side, side, 0, 0, SIZE, SIZE);
  bitmap.close?.();
  const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", 0.9));
  if (!blob) throw new Error("That photo couldn't be prepared. Try another one.");
  return blob;
}
