import { NextResponse, type NextRequest } from "next/server";

import { asStudent } from "@/lib/account";
import { crossSite, failed, readBody, relay, scope } from "@/lib/me-routes";

// The account's copy of the finished mock tests for one syllabus.

type Context = RouteContext<"/api/me/[level]/[syllabusId]/mocks">;

export async function GET(_request: NextRequest, ctx: Context) {
  const { level: slug, syllabusId } = await ctx.params;
  const target = scope(slug, syllabusId);
  if (!target) return NextResponse.json({ error: "unknown syllabus" }, { status: 404 });
  try {
    return relay(await asStudent(`/v1/me/levels/${target.level}/mocks/${target.syllabusId}`));
  } catch (error) {
    return failed(error);
  }
}

export async function POST(request: NextRequest, ctx: Context) {
  const refused = crossSite(request);
  if (refused) return refused;
  const { level: slug, syllabusId } = await ctx.params;
  const target = scope(slug, syllabusId);
  if (!target) return NextResponse.json({ error: "unknown syllabus" }, { status: 404 });
  const body = await readBody(request);
  if (body instanceof NextResponse) return body;
  if (typeof body !== "object" || body === null || Array.isArray(body)) {
    return NextResponse.json({ error: "not a mock test" }, { status: 400 });
  }
  try {
    // The syllabus comes from the address, never from the body.
    return relay(
      await asStudent(`/v1/me/levels/${target.level}/mocks`, {
        method: "POST",
        body: JSON.stringify({ ...body, syllabus_id: target.syllabusId }),
      }),
    );
  } catch (error) {
    return failed(error);
  }
}
