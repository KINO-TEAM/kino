import { mount } from "../src/companions/Screen";
import "./safe.css";

const role = location.pathname.split("/")[1];
if (
  location.origin === "http://127.0.0.1:47831" &&
  ["owner", "kitchen"].includes(role) &&
  location.href === location.origin + "/" + role + "/"
) {
  mount(role === "kitchen");
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("./worker.js").catch(() => {
      console.warn("오프라인 연습을 준비하지 못했습니다.");
    });
  }
}
