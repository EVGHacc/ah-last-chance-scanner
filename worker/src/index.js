import {
  EXPORT_CRON,
  REPORT_CRON,
  isExportMoment,
  isReportMoment,
  isScanSlot,
  scheduledAt,
} from "./slots.js";

import { dispatchWorkflow, errorDetail, sleep } from "./dispatch.js";
import { handleBakery } from "./bakery.js";
import { runGuard } from "./guard.js";

export { dispatchWorkflow, errorDetail };

function log(level, message, fields = {}) {
  console.log(JSON.stringify({ level, message, ...fields }));
}

/** Start de scan-workflow voor een scanmoment. */
export function dispatch(env, scheduled, fetchFn = fetch, wait = sleep) {
  return dispatchWorkflow(env, env.WORKFLOW_FILE, { scheduled_at: scheduled }, fetchFn, wait);
}

async function report(result, what, fields) {
  log(result.ok ? "info" : "error", result.ok ? `${what} dispatched` : `${what} dispatch failed`, {
    ...fields,
    status: result.status,
    ...(result.detail ? { detail: result.detail } : {}),
  });
  if (!result.ok) {
    const why = result.detail ? `: ${result.detail}` : "";
    throw new Error(`${what} dispatch failed (HTTP ${result.status}${why})`);
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/bakkerij") return handleBakery(request, env);
    return new Response("Not found", { status: 404 });
  },
  async scheduled(controller, env) {
    if (controller.cron === EXPORT_CRON) {
      // De cron vuurt in twee UTC-uren; alleen 22:45 Amsterdam start de export.
      if (!isExportMoment(controller.scheduledTime)) {
        log("info", "skip: geen exportmoment", { scheduledTime: controller.scheduledTime });
        return;
      }
      const result = await dispatchWorkflow(env, env.EXPORT_WORKFLOW_FILE, null);
      await report(result, "export", { scheduled_at: scheduledAt(controller.scheduledTime) });
      return;
    }
    if (controller.cron === REPORT_CRON) {
      // De cron vuurt in twee UTC-uren; alleen zondag 23:15 Amsterdam start het weekrapport.
      if (!isReportMoment(controller.scheduledTime)) {
        log("info", "skip: geen rapportmoment", { scheduledTime: controller.scheduledTime });
        return;
      }
      const result = await dispatchWorkflow(env, env.REPORT_WORKFLOW_FILE, null);
      await report(result, "report", { scheduled_at: scheduledAt(controller.scheduledTime) });
      return;
    }
    if (!isScanSlot(controller.scheduledTime)) {
      log("info", "skip: geen scanmoment", { scheduledTime: controller.scheduledTime });
      return;
    }
    const scheduled = scheduledAt(controller.scheduledTime);
    const result = await dispatch(env, scheduled);
    try {
      await runGuard(env, controller.scheduledTime, result.ok);
    } catch (error) {
      log("error", "guard mislukt", { type: error?.name ?? "Error" });
    }
    await report(result, "scan", { scheduled_at: scheduled });
  },
};
