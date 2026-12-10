/**
 * OmniRevive-OS — Resilient Centralized API Client
 * Features:
 * Requests go to one endpoint and never turn errors into success.
 */

import { showToast as sonnerShowToast } from "../utils/toast.js";

export function showToast(msg, type = "info") {
  return sonnerShowToast(msg, type);
}

export async function safeApiCall(url, method = "GET", body = null, headers = {}) {
  let response;
  try {
    response = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json", ...headers },
      body: body === null ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(6000),
    });
  } catch (cause) {
    throw new Error(method === "GET" ? "Service unavailable. Try again shortly." :
      "No confirmation received. Check the result before trying again.", { cause });
  }
  if (!response.ok) {
    const messages = {
      401: "Sign in to continue.",
      403: "You don't have access to this action.",
      429: "Request limit reached. Try again later.",
    };
    throw new Error(messages[response.status] || `Request failed (HTTP ${response.status}).`);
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
