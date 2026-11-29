import { NextResponse, type NextRequest } from "next/server";

import { asStudent } from "@/lib/account";
import { crossSite, failed, readBody, relay, scope } from "@/lib/me-routes";

// The account's copy of one syllabus's progress. The browser merges it with
// its own (lib/sync.ts) and sends back the result.

type Context = RouteContext<"/api/me/[level]/[syllabusId]/progress">;

export async function GET(_request: NextRequest, ctx: Context) {
  const { level: slug, syllabusId } = await ctx.params;
  const target = scope(slug, syllabusId);
  if (!target) return NextResponse.json({ error: "unknown syllabus" }, { status: 404 });
  try {
    return relay(await asStudent(`/v1/me/levels/${target.level}/progress/${target.syllabusId}`));
  } catch (error) {
    return failed(error);
  }
}

export async function PUT(request: NextRequest, ctx: Context) {
  const refused = crossSite(request);
  if (refused) return refused;
  const { level: slug, syllabusId } = await ctx.params;
  const target = scope(slug, syllabusId);
  if (!target) return NextResponse.json({ error: "unknown syllabus" }, { status: 404 });
  const body = await readBody(request);
  if (body instanceof NextResponse) return body;
  try {
    return relay(
      await asStudent(`/v1/me/levels/${target.level}/progress/${target.syllabusId}`, {
        method: "PUT",
        body: JSON.stringify({ data: body }),
      }),
    );
  } catch (error) {
    return failed(error);
  }
}
