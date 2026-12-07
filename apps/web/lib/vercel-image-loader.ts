// Photographs on Vercel are resized by Vercel's own image service.
//
// Deployed as two Services (vercel.json), the project never got the
// /_next/image route a plain Next.js project gets: on the live site both it and
// /_vercel/image answered 404 (checked 2026-12-07), so every photograph was
// missing. The service is turned on by the `images` block in vercel.json, and
// this loader asks it directly instead of through a route that is not there.
// The widths here must stay inside that block's `sizes`, and the quality inside
// its `qualities`, or the service refuses the request.
//
// Used only on Vercel (next.config.ts). Elsewhere Next.js resizes the photos
// itself through /_next/image, as before.
export default function vercelImageLoader({
  src,
  width,
  quality,
}: {
  src: string;
  width: number;
  quality?: number;
}): string {
  const params = new URLSearchParams({ url: src, w: String(width), q: String(quality ?? 75) });
  return `/_vercel/image?${params.toString()}`;
}
