// The public lead form allows a few submissions per IP address in a fixed window
// (backend/app/modules/leads/lead_forms/public_service.py). Every e2e test comes from the same
// address, so a full run on two browsers would use the budget up and later tests would see
// "Please try again later." Tests that send the public form clear those counters first, through
// the same Upstash-compatible Redis REST proxy the API uses.

const REDIS_REST_URL = process.env.REDIS_REST_URL ?? "";
const REDIS_REST_TOKEN = process.env.REDIS_REST_TOKEN ?? "";

const PUBLIC_FORM_LIMITS = ["lead_form_submit_ip", "lead_form_view_ip"];

async function redis(command: string[]): Promise<unknown> {
  const response = await fetch(REDIS_REST_URL, {
    method: "POST",
    headers: { Authorization: `Bearer ${REDIS_REST_TOKEN}`, "Content-Type": "application/json" },
    body: JSON.stringify(command),
  });
  if (!response.ok) throw new Error(`Redis REST ${command[0]} failed: ${response.status}`);
  const data = (await response.json()) as { result?: unknown };
  return data.result;
}

/** Clear the public form's per-IP rate-limit counters (keys `<prefix>:<env>:<name>:<digest>`). */
export async function resetPublicFormLimits(): Promise<void> {
  if (!REDIS_REST_URL) throw new Error("REDIS_REST_URL is not set for the e2e run");
  for (const name of PUBLIC_FORM_LIMITS) {
    const keys = await redis(["KEYS", `*:${name}:*`]);
    if (Array.isArray(keys) && keys.length > 0) {
      await redis(["DEL", ...keys.map(String)]);
    }
  }
}
