import { createServer } from "node:http";
import { readFileSync } from "node:fs";
import { roles, origin, output, types } from "./files.mjs";

const routes = new Map();
try {
  for (const role of Object.keys(roles)) {
    for (const [name, type] of Object.entries(types)) {
      routes.set("/" + role + "/" + name, { type, body: readFileSync(output(role, name)) });
    }
  }
} catch (error) {
  if (error.code !== "ENOENT") throw error;
  console.error(
    "연습 파일이 없습니다. 저장소 루트에서 node apps/web/install/build.mjs 를 먼저 실행하세요.",
  );
  process.exit(1);
}
const server = createServer((req, res) => {
  const file = routes.get(req.url);
  if (req.method !== "GET" || req.headers.host !== new URL(origin).host || !file) {
    res.writeHead(404, { "Content-Type": "text/plain" }).end("Not found");
    return;
  }
  res
    .writeHead(200, {
      "Content-Type": file.type,
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      "Content-Security-Policy":
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src data:; img-src 'self' data:; connect-src 'self'; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    })
    .end(file.body);
});
server.on("error", (error) => {
  if (error.code !== "EADDRINUSE") throw error;
  console.error("47831 포트가 사용 중입니다. 기존 연습 서버가 실행 중인지 확인하세요.");
  process.exitCode = 1;
});
server.listen(Number(new URL(origin).port), "127.0.0.1", () => {
  for (const role of Object.keys(roles)) console.log(origin + "/" + role + "/");
});
