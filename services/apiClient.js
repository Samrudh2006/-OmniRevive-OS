/**
 * OmniRevive-OS: Resilient Centralized API Client
 * Features:
 * Requests go to one endpoint and never turn errors into success.
 */

import { showToast as sonnerShowToast } from "../utils/toast.js?v=1315572934";

export function showToast(msg, type = "info") {
  return sonnerShowToast(msg, type);
}

async function sendRequest(url, method, body, headers) {
  return fetch(url, {
    method,
    headers: { "Content-Type": "application/json", ...headers },
    credentials: "same-origin",
    body: body === null ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(6000),
  });
}

function gateMessage(payload) {
  // Gated routes answer with { error: "AUTH_REQUIRED" | "BROWSER_SESSION_ONLY", message }.
  if (payload && typeof payload.error === "string" && typeof payload.message === "string") {
    return payload.message;
  }
  // A scope refusal answers with a plain { detail: "..." }, which is the
  // product's own sentence about who may read the records. Show that rather
  // than a generic "you don't have access": the sentence says what the records
  // are and which key reads them.
  if (payload && typeof payload.detail === "string" && payload.detail.trim()) {
    return payload.detail;
  }
  return null;
}

export async function safeApiCall(url, method = "GET", body = null, headers = {}) {
  let response;
  try {
    response = await sendRequest(url, method, body, headers);
  } catch (cause) {
    throw new Error(method === "GET" ? "Service unavailable. Try again shortly." :
      "No confirmation received. Check the result before trying again.", { cause });
  }
  if (response.status === 401 && typeof window.__ensureDemoSession === "function") {
    // A browser demo session may have expired or never been issued; refresh once.
    const refreshed = await window.__ensureDemoSession(true);
    if (refreshed) {
      try {
        response = await sendRequest(url, method, body, headers);
      } catch (cause) {
        throw new Error("No confirmation received. Check the result before trying again.", { cause });
      }
    }
  }
  if (!response.ok) {
    let detail = null;
    try {
      detail = await response.json();
    } catch (cause) {
      detail = null;
    }
    const messages = {
      401: "This action needs a browser demo session. Reload the page and try again.",
      403: "You don't have access to this action.",
      429: "Request limit reached. Try again later.",
    };
    throw new Error(gateMessage(detail) || messages[response.status] || `Request failed (HTTP ${response.status}).`);
  }
  let result;
  try {
    result = await response.json();
  } catch (cause) {
    throw new Error("The service returned an unreadable response.", { cause });
  }
  if (result === null || typeof result !== "object" || result.success === false) {
    throw new Error("The service did not confirm the request.");
  }
  return result.data !== undefined ? result.data : result;
}

export const apiClient = {
  get: (url) => safeApiCall(url, "GET"),
  post: (url, body) => safeApiCall(url, "POST", body)
};
