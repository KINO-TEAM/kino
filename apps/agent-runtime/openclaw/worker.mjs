// One request per process. No Gateway, user config, memory, providers or built-in tools.
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { createInterface } from "node:readline";

const [major, minor] = process.versions.node.split(".").map(Number);
if (major !== 24 || minor < 16) throw new Error("KINO requires Node >=24.16.0 <25");
const manifest = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const expected = manifest("./package.json").dependencies.openclaw;
const installed = manifest("./node_modules/openclaw/package.json").version;
if (installed !== expected)
  throw new Error("OpenClaw version mismatch. Run npm ci --ignore-scripts.");

// The full distribution includes database clients. Reject them even on a transitive import.
registerHooks({
  resolve(specifier, context, nextResolve) {
    const resolved = nextResolve(specifier, context);
    if (
      resolved.url === "node:sqlite" ||
      /\/node_modules\/(?:pg|pg-native|kysely|postgres|better-sqlite3|sqlite3)\//.test(resolved.url)
    )
      throw new Error("Database modules disabled");
    return resolved;
  },
});
const { Agent } = await import("openclaw/plugin-sdk/agent-core");
if (typeof Agent !== "function") throw new Error("OpenClaw Agent Core unavailable");
if (process.argv[2] === "--check") {
  // Test the active module resolver without ever executing a database driver.
  for (const name of ["node:sqlite", "pg", "kysely"]) {
    try {
      import.meta.resolve(name);
    } catch (error) {
      if (error.message === "Database modules disabled") continue;
      throw error;
    }
    throw new Error("DB guard inactive");
  }
  console.log("OpenClaw Agent Core", installed, "Node", process.versions.node);
  process.exit(0);
}

const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
const input = lines[Symbol.asyncIterator]();
async function receive() {
  const { value, done } = await input.next();
  if (done) throw new Error("Host closed");
  return JSON.parse(value);
}
function send(message) {
  process.stdout.write(JSON.stringify(message) + "\n");
}

async function run({ tools, guide, question }) {
  // The host supplies the same synthetic model used by the AFT-01 control.
  // The SDK owns turns, tool dispatch and tool result messages.
  const model = { id: "kino-offline", provider: "kino", api: "kino-synthetic", reasoning: false };
  async function streamFn(_, context) {
    const results = context.messages
      .filter((m) => m.role === "toolResult")
      .map((m) => {
        if (m.isError || m.content.length !== 1 || m.content[0].type !== "text")
          throw new Error("Tool failed");
        return [m.toolCallId, m.toolName, m.content[0].text];
      });
    send({ type: "decide", results });
    const action = await receive();
    const calls = Array.isArray(action);
    const message = {
      role: "assistant",
      model: model.id,
      api: model.api,
      provider: model.provider,
      timestamp: Date.now(),
      stopReason: calls ? "toolUse" : "stop",
      content: calls
        ? action.map(({ id, name, args }) => ({ type: "toolCall", id, name, arguments: args }))
        : [{ type: "text", text: action }],
      usage: {
        input: 0,
        output: 0,
        totalTokens: 0,
        cacheRead: 0,
        cacheWrite: 0,
        cost: { input: 0, output: 0, total: 0, cacheRead: 0, cacheWrite: 0 },
      },
    };
    return {
      async *[Symbol.asyncIterator]() {
        yield { type: "done", reason: message.stopReason, message };
      },
      async result() {
        return message;
      },
    };
  }
  const agent = new Agent({
    toolExecution: "parallel",
    initialState: {
      model,
      systemPrompt: guide,
      tools: tools.map((tool) => ({
        ...tool,
        label: tool.name,
        async execute(id, args) {
          send({ type: "read", id, name: tool.name, args });
          const reply = await receive();
          if (reply.id !== id) throw new Error("Unexpected tool reply");
          return { content: [{ type: "text", text: reply.value }], details: {} };
        },
      })),
    },
    streamFn,
  });
  await agent.prompt(question);
  const last = agent.state.messages.at(-1);
  if (
    last?.role !== "assistant" ||
    last.stopReason !== "stop" ||
    last.content.length !== 1 ||
    last.content[0].type !== "text"
  )
    throw new Error("Incomplete turn");
  send({ type: "finish", action: last.content[0].text });
}

try {
  await run(await receive());
} catch {
  process.exitCode = 1;
} finally {
  lines.close();
  process.stdin.pause();
}
