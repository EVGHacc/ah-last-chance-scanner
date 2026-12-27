/**
 * Ja/Nee-knoppen uit de mail voor nieuwe Bakkerij-producten.
 *
 * GET  /bakkerij?p=&d=&t=&s=  -> bevestigingspagina met één knop (start niets; linkscanners in
 *                                mailprogramma's openen links soms automatisch).
 * POST /bakkerij?p=&d=&t=&s=  -> controleert de HMAC-handtekening en start bakkerij.yml.
 *
 * De handtekening is HMAC-SHA256 (hex) over "productnummer\nbeslissing\ntitel" met
 * BAKERY_LINK_SECRET; dezelfde berekening staat in src/ah_scanner/bakery.py.
 */
import { dispatchWorkflow } from "./dispatch.js";

const DECISIONS = new Set(["ja", "nee"]);
const MAX_TITLE = 120;

export async function sign(secret, productId, decision, title) {
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, [
    "sign",
  ]);
  const mac = await crypto.subtle.sign("HMAC", key, enc.encode(`${productId}\n${decision}\n${title}`));
  return [...new Uint8Array(mac)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function equal(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

const escapeHtml = (text) =>
  String(text).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function page(status, title, body) {
  const html =
    '<!doctype html><html lang="nl"><head><meta charset="utf-8">' +
    '<meta name="viewport" content="width=device-width,initial-scale=1">' +
    `<title>${escapeHtml(title)}</title></head>` +
    '<body style="font-family:-apple-system,Segoe UI,Arial,sans-serif;max-width:520px;margin:32px auto;padding:0 16px">' +
    `<h2>${escapeHtml(title)}</h2>${body}</body></html>`;
  return new Response(html, {
    status,
    headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", "X-Robots-Tag": "noindex" },
  });
}

export async function handleBakery(request, env, fetchFn = fetch, wait) {
  const url = new URL(request.url);
  const p = url.searchParams.get("p") ?? "";
  const d = url.searchParams.get("d") ?? "";
  const t = (url.searchParams.get("t") ?? "").slice(0, MAX_TITLE);
  const s = url.searchParams.get("s") ?? "";
  if (!/^[1-9][0-9]{0,9}$/.test(p) || !DECISIONS.has(d)) {
    return page(400, "Ongeldige link", "<p>Deze link is niet compleet.</p>");
  }
  if (!env.BAKERY_LINK_SECRET) {
    return page(503, "Nog niet ingesteld", "<p>BAKERY_LINK_SECRET ontbreekt in de Worker.</p>");
  }
  if (!equal(s, await sign(env.BAKERY_LINK_SECRET, p, d, t))) {
    return page(403, "Link niet geldig", "<p>Deze link is niet door de scanner gemaakt.</p>");
  }
  const label = d === "ja" ? "Ja, in de scanner" : "Nee, niet in de scanner";
  if (request.method === "GET") {
    const action = escapeHtml(url.pathname + url.search);
    return page(
      200,
      label,
      `<p><b>${escapeHtml(t)}</b></p>` +
        `<form method="post" action="${action}">` +
        '<button type="submit" style="font-size:18px;padding:10px 24px;border-radius:8px">Bevestig</button>' +
        "</form>",
    );
  }
  if (request.method !== "POST") return page(405, "Niet toegestaan", "");
  const inputs = { product_id: p, decision: d, title: t };
  const result = await dispatchWorkflow(env, env.BAKERY_WORKFLOW_FILE, inputs, fetchFn, wait);
  console.log(JSON.stringify({ level: result.ok ? "info" : "error", message: "bakery decision", product_id: p, decision: d, status: result.status }));
  if (!result.ok) {
    return page(502, "Niet gelukt", `<p>GitHub gaf status ${Number(result.status)}. Probeer het later opnieuw.</p>`);
  }
  return page(200, "Opgeslagen", `<p><b>${escapeHtml(t)}</b>: ${escapeHtml(label)}.</p><p>Dit geldt vanaf de volgende scan.</p>`);
}
