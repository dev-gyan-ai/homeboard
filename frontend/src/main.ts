// Placeholder page for the local stack (S0-003). S0-005 replaces it with the real React app.
const app = document.querySelector<HTMLElement>("#app");

if (app) {
  const heading = document.createElement("h1");
  heading.textContent = "HomeBoard — local stack is running";
  const status = document.createElement("p");
  status.textContent = "API: checking…";
  app.append(heading, status);

  fetch("/api/health")
    .then((res) => {
      status.textContent = `API: ${res.ok ? "ok" : `error ${res.status}`}`;
    })
    .catch(() => {
      status.textContent = "API: unreachable";
    });
}
