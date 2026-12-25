import type { components } from "./schema";

type Frame = components["schemas"]["WireFrame"];
declare const frame: Frame;
if (frame.type === "agent.query") {
  const entity = frame.payload.entity;
  if (entity?.type === "draft") {
    // @ts-expect-error A local draft cannot identify a saved order.
    entity.id;
  }
  // @ts-expect-error Raw actions are outside the event vocabulary.
  frame.payload.recent_actions.push({ event: "approve", seconds_ago: 0 });
}
// @ts-expect-error A stream cannot approve a transaction.
const approval: Frame["type"] = "approve";
