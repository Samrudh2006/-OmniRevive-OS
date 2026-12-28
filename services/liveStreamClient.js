/**
 * OmniRevive-OS Real-Time Telemetry & Live Stream Client
 * - Fetches real-world public Forex rates (open.er-api.com)
 * - Pings the bank rails and drives the live clock
 *
 * The SSE transaction stream and the orchestration terminal it wrote into were
 * removed on 28 Dec 2026: no element with that id or class exists in any page
 * this repository serves, so the stream rendered nothing and the "simulated
 * feed" caption added for it could never appear. The stream itself is not
 * restored until a real user asks for a live feed.
 */

import { showToast } from "../utils/toast.js?v=1315572934";

let eventSource = null;
let liveForexInterval = null;

export function initLiveTelemetryStream() {
  initForexTicker();
  initBankPingerLoop();
  initCommandPalette();
  initLiveClock();
}

/**
 * 1. Live Public Forex Ticker from open.er-api.com
 */
async function initForexTicker() {
  async function updateForex() {
    try {
      const resp = await fetch("https://omnirevive-os.onrender.com/api/v1/telemetry/forex-rates");
      if (resp.ok) {
        const data = await resp.json();
        const rates = data.rates || {};
        // No invented fallback rate: a missing quote reads as an em dash.
        const fmtRate = (v) => (typeof v === "number" && isFinite(v) ? "\u20b9" + v.toFixed(2) : "n/a");
        const usdInr = fmtRate(rates.USD_INR);
        const eurInr = fmtRate(rates.EUR_INR);
        const gbpInr = fmtRate(rates.GBP_INR);

        const tickerEl = document.getElementById("os-forex-ticker");
        if (tickerEl) {
          tickerEl.innerHTML = `
            <span class="inline-flex items-center gap-1.5"><span class="text-emerald-400 font-bold">USD/INR</span> <span class="mono font-semibold">${usdInr}</span></span>
            <span class="text-slate-600">|</span>
            <span class="inline-flex items-center gap-1.5"><span class="text-sky-400 font-bold">EUR/INR</span> <span class="mono font-semibold">${eurInr}</span></span>
            <span class="text-slate-600">|</span>
            <span class="inline-flex items-center gap-1.5"><span class="text-amber-400 font-bold">GBP/INR</span> <span class="mono font-semibold">${gbpInr}</span></span>
          `;
        }
      }
    } catch (e) {
      console.warn("Forex ticker update error:", e);
    }
  }

  updateForex();
  liveForexInterval = setInterval(updateForex, 60000);
}

/**
 * 1b. Real Bank Rails Health Pinger
 */
async function initBankPingerLoop() {
  async function updateBankPings() {
    try {
      const resp = await fetch("https://omnirevive-os.onrender.com/api/v1/telemetry/bank-pings");
      if (resp.ok) {
        const data = await resp.json();
        const rails = data.rails || [];
        
        const railUp = r => r && (r.status === "Operational" || r.status === "Degraded") && r.latency_ms != null;
        const setChip = (el, label, r, fallbackClass) => {
          if (!el) return;
          const ok = railUp(r);
          el.className = ok
            ? "px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 mono font-bold transition-all"
            : "px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-300 border border-rose-500/30 mono font-bold transition-all";
          el.innerText = ok ? `${label}: ${Math.round(r.latency_ms)}ms` : `${label}: n/a`;
        };

        // Rail chips use the real rail names returned by the probe
        const razorpay = rails.find(r => r.rail.includes("Razorpay"));
        setChip(document.getElementById("os-rail-hdfc"), "Razorpay", razorpay);

        const phonepe = rails.find(r => r.rail.includes("PhonePe"));
        setChip(document.getElementById("os-rail-sbi"), "PhonePe", phonepe);

        // CAS Mutex Lock Latency: this deployment does not measure it, so it is
        // not printed. A random number here used to pass as a measurement.
        const casEl = document.getElementById("os-rail-cas");
        if (casEl) {
          casEl.innerText = "CAS: not measured";
        }
      }
    } catch (e) {
      console.warn("Bank pings update error:", e);
    }
  }

  updateBankPings();
  setInterval(updateBankPings, 20000);
}

/**
 * 3. macOS Spotlight / Raycast Command Palette (⌘K / Ctrl+K)
 */
function initCommandPalette() {
  // Ctrl/Cmd+K belongs to the search palette in js/app-inline-1.js. This file
  // bound the same chord to the older OS palette, so once this module finished
  // loading, one keypress opened both palettes stacked on top of each other.
  // This listener keeps only the Escape close, which is idempotent.
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeCommandPalette();
    }
  });
}

export function toggleCommandPalette() {
  const palette = document.getElementById("os-command-palette-modal");
  if (!palette) return;

  const isClosed = palette.classList.contains("hidden");
  if (isClosed) {
    palette.classList.remove("hidden");
    palette.classList.add("flex");
    const input = document.getElementById("os-palette-search");
    if (input) {
      input.value = "";
      setTimeout(() => input.focus(), 60);
    }
  } else {
    closeCommandPalette();
  }
}

export function closeCommandPalette() {
  const palette = document.getElementById("os-command-palette-modal");
  if (palette) {
    palette.classList.add("hidden");
    palette.classList.remove("flex");
  }
}

export function executePaletteAction(actionName) {
  closeCommandPalette();
  switch (actionName) {
    case "simulate_hdfc_504":
      showToast("Simulating HDFC 504 Timeout on Live Switch...", "warning");
      const hdfcBtn = document.querySelector('[data-scenario="hdfc_504"]') || document.querySelector('#btn-sim-hdfc');
      if (hdfcBtn) hdfcBtn.click();
      break;
    case "open_copilot":
      if (typeof window.toggleAiCopilotDrawer === "function") window.toggleAiCopilotDrawer();
      break;
    case "open_cedar":
      if (typeof window.openAwsCedarModal === "function") window.openAwsCedarModal();
      break;
    case "toggle_theme":
      if (typeof window.toggleThemeMode === "function") window.toggleThemeMode();
      break;
    case "toggle_sound":
      if (typeof window.toggleUiSounds === "function") {
        const state = window.toggleUiSounds();
        if (typeof showToast === "function") showToast(state ? " UI Micro-Interaction Sounds ENABLED" : " UI Micro-Interaction Sounds MUTED", "info");
      }
      break;
    case "launch_control_plane":
      if (typeof window.launchControlPlane === "function") window.launchControlPlane('overview');
      break;
    default:
      showToast(`Executed: ${actionName}`, "info");
  }
}

/**
 * 4. Live Clock (IST) in OS Status Bar
 */
function initLiveClock() {
  function updateClock() {
    const clockEl = document.getElementById("os-status-clock");
    if (clockEl) {
      const now = new Date();
      const istTime = now.toLocaleTimeString("en-IN", {
        timeZone: "Asia/Kolkata",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false
      });
      clockEl.innerText = `${istTime} IST`;
    }
  }

  updateClock();
  setInterval(updateClock, 1000);
}
