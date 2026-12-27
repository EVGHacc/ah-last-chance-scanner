/** Workflow-dispatch naar GitHub (gedeeld door cron en Bakkerij-knoppen). */
const RETRY_DELAYS_MS = [0, 1000, 3000];
export const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Start een workflow via workflow_dispatch. Herhaalt alleen bij tijdelijke fouten (429, 5xx,
 * netwerk); andere fouten (bijv. 401/403/404/422) stoppen direct. Het token wordt nooit gelogd.
 */
export async function dispatchWorkflow(env, workflowFile, inputs, fetchFn = fetch, wait = sleep) {
  const url = `https://api.github.com/repos/${env.GITHUB_REPO}/actions/workflows/${workflowFile}/dispatches`;
  const payload = { ref: env.GITHUB_REF };
  if (inputs) payload.inputs = inputs;
  const body = JSON.stringify(payload);
  let lastStatus = 0;
  let lastDetail = "";
  for (const delay of RETRY_DELAYS_MS) {
    if (delay) await wait(delay);
    try {
      const response = await fetchFn(url, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.GITHUB_TOKEN}`,
          Accept: "application/vnd.github+json",
          "X-GitHub-Api-Version": "2022-11-28",
          "User-Agent": "ah-scan-trigger",
          "Content-Type": "application/json",
        },
        body,
      });
      lastStatus = response.status;
      if (response.status === 204) return { ok: true, status: 204 };
      lastDetail = redact(await errorDetail(response), env.GITHUB_TOKEN);
      if (response.status !== 429 && response.status < 500) break;
    } catch {
      lastStatus = 0;
      lastDetail = "";
    }
  }
  return lastDetail ? { ok: false, status: lastStatus, detail: lastDetail } : { ok: false, status: lastStatus };
}

/** Haal het token uit een tekst (voor het geval GitHub het ooit terugstuurt). */
function redact(text, token) {
  return token ? text.split(token).join("***") : text;
}

/**
 * Korte, veilige reden van GitHub bij een fout (alleen de "message" en de vereiste rechten uit
 * de header); nooit de volledige body en nooit het token. Leeg als er niets te lezen is.
 */
export async function errorDetail(response) {
  let message = "";
  try {
    const text = typeof response.text === "function" ? await response.text() : "";
    message = String(JSON.parse(text).message ?? "");
  } catch {
    message = "";
  }
  const headers = response.headers;
  const needs = typeof headers?.get === "function" ? headers.get("x-accepted-github-permissions") : "";
  const clean = (value) => String(value ?? "").replace(/[^A-Za-z0-9 _.,:;=()/'-]/g, " ").replace(/\s+/g, " ").trim();
  const parts = [clean(message).slice(0, 100), needs ? `nodig: ${clean(needs).slice(0, 60)}` : ""];
  return parts.filter(Boolean).join("; ");
}

