/**
 * Bewaking van de scans, vanuit de Worker zelf (dus zonder GitHub-machine).
 *
 * Bij elk scanmoment:
 * 1. Annuleer runs van scan.yml die langer dan STUCK_MIN minuten wachten; zo'n run houdt de
 *    concurrency-groep bezet, waardoor alle volgende scans niet starten.
 * 2. Mail als er ALARM_MIN minuten geen geslaagde scan is geweest.
 *
 * De Worker bewaart niets. Eén mail per storing volgt uit de Idempotency-Key van Resend: sleutel en
 * inhoud hangen alleen af van de dag en de laatste geslaagde scan, dus een herhaling is geen nieuwe mail.
 */
import { amsterdamMinutes, floorToMinute, START_MIN } from "./slots.js";
import { sleep } from "./dispatch.js";

const STUCK_MIN = 10;
const ALARM_MIN = 15;
const WAITING = new Set(["queued", "pending", "waiting", "requested"]);
const RETRY_DELAYS_MS = [0, 1000, 3000];
const MINUTE = 60000;

const clock = new Intl.DateTimeFormat("nl-NL", {
  timeZone: "Europe/Amsterdam",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

function log(level, message, fields = {}) {
  console.log(JSON.stringify({ level, message, ...fields }));
}

function github(env) {
  return {
    Authorization: `Bearer ${env.GITHUB_TOKEN}`,
    Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "ah-scan-trigger",
  };
}

/** Runs van scan.yml van vandaag, of null als GitHub ze niet geeft. */
async function todaysRuns(env, day, fetchFn, wait) {
  const url =
    `https://api.github.com/repos/${env.GITHUB_REPO}/actions/workflows/${env.WORKFLOW_FILE}/runs` +
    `?per_page=100&created=${encodeURIComponent(`>=${day}`)}`;
  for (const delay of RETRY_DELAYS_MS) {
    if (delay) await wait(delay);
    try {
      const response = await fetchFn(url, { headers: github(env) });
      if (response.status === 200) return (await response.json()).workflow_runs ?? [];
      log("error", "guard: runs niet leesbaar", { status: response.status });
      if (response.status !== 429 && response.status < 500) return null;
    } catch {
      log("error", "guard: runs niet leesbaar", { status: 0 });
    }
  }
  return null;
}

async function cancelStuck(env, runs, now, fetchFn) {
  let cancelled = 0;
  for (const run of runs) {
    if (!WAITING.has(run.status) || now - Date.parse(run.created_at) < STUCK_MIN * MINUTE) continue;
    let status = 0;
    try {
      const url = `https://api.github.com/repos/${env.GITHUB_REPO}/actions/runs/${run.id}/cancel`;
      status = (await fetchFn(url, { method: "POST", headers: github(env) })).status;
    } catch {
      // status blijft 0; het volgende scanmoment probeert het opnieuw
    }
    if (status === 202) cancelled += 1;
    log(status === 202 ? "info" : "error", "guard: vastgelopen scan annuleren", { run_id: run.id, status });
  }
  return cancelled;
}

async function sendAlarm(env, key, since, fetchFn) {
  if (!(env.RESEND_API_KEY && env.AH_MAIL_FROM && env.AH_MAIL_TO)) {
    log("error", "guard: alarm niet gemaild, mailinstellingen ontbreken");
    return "missing-config";
  }
  const text = [
    since === null
      ? "De scans konden niet worden gestart en GitHub gaf geen overzicht van de runs."
      : `Sinds ${clock.format(new Date(since))} is er geen geslaagde AH-scan geweest. Tot dit is opgelost, krijg je geen aanbiedingen.`,
    "",
    "Controleer in deze volgorde:",
    `1. De runs: https://github.com/${env.GITHUB_REPO}/actions/workflows/${env.WORKFLOW_FILE}`,
    "   Staan ze op 'Queued', dan wijst GitHub geen machine toe: https://www.githubstatus.com",
    "   Zijn ze rood, open dan de laatste run voor de foutmelding.",
    "2. Zijn er geen nieuwe runs, controleer dan de secret GITHUB_TOKEN van de Worker ah-scan-trigger.",
    "",
    "Scans die langer dan 10 minuten wachten, worden automatisch geannuleerd. Je krijgt één mail per storing.",
  ].join("\n");
  let status = 0;
  try {
    const response = await fetchFn("https://api.resend.com/emails", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.RESEND_API_KEY}`,
        "Content-Type": "application/json",
        "User-Agent": "ah-scan-trigger",
        "Idempotency-Key": key,
      },
      body: JSON.stringify({
        from: env.AH_MAIL_FROM,
        to: [env.AH_MAIL_TO],
        subject: "AH scanner: geen geslaagde scan",
        text,
      }),
    });
    status = response.status;
  } catch {
    // status blijft 0; het volgende scanmoment probeert het opnieuw
  }
  // 409: deze sleutel is al gebruikt, dus de mail voor deze storing is er al.
  const ok = (status >= 200 && status < 300) || status === 409;
  log(ok ? "info" : "error", "guard: alarm", { status });
  return ok ? "sent" : "failed";
}

export async function runGuard(env, scheduledTime, dispatchOk, fetchFn = fetch, wait = sleep) {
  const now = floorToMinute(scheduledTime);
  const sinceStart = amsterdamMinutes(now) - START_MIN;
  if (sinceStart < STUCK_MIN) return { cancelled: 0, alarm: "none" }; // er kan nog niets vastzitten
  const day = new Date(now).toISOString().slice(0, 10); // het scanvenster valt binnen één UTC-dag
  const runs = await todaysRuns(env, day, fetchFn, wait);
  if (runs === null) {
    // Eén leesfout is geen storing; samen met een geweigerde aanvraag wel (bijv. verlopen token).
    if (dispatchOk || sinceStart < ALARM_MIN) return { cancelled: 0, alarm: "unknown" };
    return { cancelled: 0, alarm: await sendAlarm(env, `ah-alarm-${day}-github`, null, fetchFn) };
  }
  const cancelled = await cancelStuck(env, runs, now, fetchFn);
  const successes = runs.filter((run) => run.conclusion === "success").map((run) => Date.parse(run.updated_at));
  const since = Math.max(now - sinceStart * MINUTE, ...successes);
  if (now - since < ALARM_MIN * MINUTE) return { cancelled, alarm: "none" };
  return { cancelled, alarm: await sendAlarm(env, `ah-alarm-${day}-${since}`, since, fetchFn) };
}
