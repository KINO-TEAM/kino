export const roles = { owner: "점주", kitchen: "주방" };
export const origin = "http://127.0.0.1:47831";
export const types = {
  "": "text/html",
  "app.js": "text/javascript",
  "app.css": "text/css",
  "favicon.svg": "image/svg+xml",
  "kino-192.png": "image/png",
  "kino-512.png": "image/png",
  "app.webmanifest": "application/manifest+json",
  "worker.js": "text/javascript",
};
export function output(role, name) {
  return new URL(
    "../../../.tools/companion/dist/" + role + "/" + (name || "index.html"),
    import.meta.url,
  );
}
