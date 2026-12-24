if (
  import.meta.env.DEV &&
  ["localhost", "127.0.0.1"].includes(location.hostname) &&
  location.pathname === "/companion.html" &&
  !location.hash &&
  /^\?practice=(owner|kitchen)$/.test(location.search)
) {
  void import("./Screen").then(({ mount }) => mount(location.search === "?practice=kitchen"));
}
