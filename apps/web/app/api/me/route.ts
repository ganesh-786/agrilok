import { NextResponse, type NextRequest } from "next/server";

import { endAccount, hasAccount, startAccount } from "@/lib/account";
import { clientAddress } from "@/lib/client-address";
import { ACCOUNTS_ENABLED, SIGNUPS_PER_DAY, SIGNUPS_PER_HOUR } from "@/lib/config";
import { crossSite, failed, NO_STORE } from "@/lib/me-routes";
import { SignupLimiter, signupLimits } from "@/lib/signup-limit";

// The student's choice to keep progress beyond this browser (ADR-0017).
//   GET     whether accounts exist on this deployment, and whether this browser has one
//   POST    make an anonymous account (no name, phone or email)
//   DELETE  delete everything the account saved, and sign this browser out

// One per server process; see lib/signup-limit.ts for why and its limits.
const signups = new SignupLimiter(signupLimits(SIGNUPS_PER_HOUR, SIGNUPS_PER_DAY));

export async function GET() {
  return NextResponse.json(
    { available: ACCOUNTS_ENABLED, signedIn: ACCOUNTS_ENABLED && (await hasAccount()) },
    { headers: NO_STORE },
  );
}

export async function POST(request: NextRequest) {
  // The Origin check stops other sites' pages, not a script, which can write
  // any Origin it likes. The per-address limit below slows a script down; it
  // needs a proxy in front that sets the address (lib/client-address.ts).
  const refused = crossSite(request);
  if (refused) return refused;
  try {
    if (await hasAccount()) {
      return NextResponse.json({ available: true, signedIn: true }, { headers: NO_STORE });
    }
    if (!ACCOUNTS_ENABLED) {
      return NextResponse.json(
        { error: "accounts are not set up" },
        { status: 503, headers: NO_STORE },
      );
    }
    // Counted only when a new account would be made, and before Supabase is
    // asked, so a refused request costs the shared sign-up limit nothing.
    const wait = signups.hit(clientAddress(request.headers));
    if (wait !== null) {
      return NextResponse.json(
        { error: "too many sign-ins" },
        { status: 429, headers: { ...NO_STORE, "retry-after": String(wait) } },
      );
    }
    await startAccount();
    return NextResponse.json({ available: true, signedIn: true }, { headers: NO_STORE });
  } catch (error) {
    return failed(error);
  }
}

export async function DELETE(request: NextRequest) {
  const refused = crossSite(request);
  if (refused) return refused;
  try {
    const deleted = await endAccount();
    return NextResponse.json({ signedIn: false, deleted }, { headers: NO_STORE });
  } catch (error) {
    return failed(error);
  }
}
