import type { components } from "./schema";

type Schemas = components["schemas"];
declare const copy: Schemas["BridgeCopy"];
declare const queued: Schemas["BridgeQueueItem"];
declare const attempt: Schemas["BridgeAttempt"];
const observed: Schemas["BridgeResult"] = { ...attempt, status: "unknown" };
// @ts-expect-error A queued copy has no attempt.
queued.attempt_id;
// @ts-expect-error A result always refers to a specific attempt.
const missing: Schemas["BridgeResult"] = { ...copy, status: "printed" };
// @ts-expect-error Dispatch acknowledgement is not evidence of output.
const confirmed: Schemas["BridgeResult"]["status"] = "confirmed";
// @ts-expect-error The device never receives a receipt body.
attempt.content;
// @ts-expect-error Registration does not issue credentials.
const issue: Schemas["BridgeRegistration"]["action"] = "issue";
