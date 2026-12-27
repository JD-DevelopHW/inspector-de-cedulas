import type {
  CelyaRemainingStepResult,
  CelyaStepResult,
  CelyaValuesPayload,
} from "../content/celyaAutofill";

const PENDING_CELYA_KEY = "cedulaAutofill.pendingCelya";
const LAST_CELYA_REPORT_KEY = "cedulaAutofill.lastCelyaReport";

interface PendingCelyaFill {
  tabId: number;
  stage: "fill_cedula" | "fill_remaining";
  values: CelyaValuesPayload;
  expiresAt: number;
}

chrome.runtime.onInstalled.addListener(() => {
  if (chrome.sidePanel?.setPanelBehavior) {
    chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => undefined);
  }
});

chrome.runtime.onStartup.addListener(() => {
  if (chrome.sidePanel?.setPanelBehavior) {
    chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => undefined);
  }
});

async function runRemainingOnTab(tabId: number, values: CelyaValuesPayload) {
  await chrome.scripting.executeScript({
    target: { tabId, allFrames: true },
    files: ["celyaAutofill.js"],
  });
  const results = await chrome.scripting.executeScript({
    target: { tabId, allFrames: true },
    func: (vals: CelyaValuesPayload) =>
      window.__celyaFillRemaining ? window.__celyaFillRemaining(vals) : null,
    args: [values],
  });

  let filledCount = 0;
  let alreadyFilledCount = 0;
  for (const r of results) {
    const res = r.result as CelyaRemainingStepResult | null;
    if (!res) continue;
    filledCount += res.filledCount;
    alreadyFilledCount += res.alreadyFilledCount;
  }

  await chrome.storage.local.set({
    [LAST_CELYA_REPORT_KEY]: {
      tabId,
      reloaded: true,
      filledCount,
      alreadyFilledCount,
      timestamp: Date.now(),
    },
  });
}

// Completa los pasos automáticamente cuando Celya termina de recargar
chrome.tabs.onUpdated.addListener(async (tabId, changeInfo) => {
  if (changeInfo.status !== "complete") return;

  const data = await chrome.storage.local.get(PENDING_CELYA_KEY);
  const pending = data[PENDING_CELYA_KEY] as PendingCelyaFill | undefined;
  if (!pending || pending.tabId !== tabId) return;

  if (Date.now() > pending.expiresAt) {
    await chrome.storage.local.remove(PENDING_CELYA_KEY);
    return;
  }

  // Pausa breve para que Celya/Select2 termine de inicializar el DOM tras la recarga
  await new Promise((r) => setTimeout(r, 400));

  try {
    if (pending.stage === "fill_cedula") {
      await chrome.storage.local.set({
        [PENDING_CELYA_KEY]: {
          ...pending,
          stage: "fill_remaining",
          expiresAt: Date.now() + 15000,
        },
      });
      await chrome.scripting.executeScript({
        target: { tabId, allFrames: true },
        files: ["celyaAutofill.js"],
      });
      const cedRes = await chrome.scripting.executeScript({
        target: { tabId, allFrames: true },
        func: (doc: string) => (window.__celyaFillCedula ? window.__celyaFillCedula(doc) : null),
        args: [pending.values.numeroDocumento],
      });
      const hits = cedRes
        .map((r) => r.result as CelyaStepResult | null)
        .filter((r): r is CelyaStepResult => r !== null && r.found);

      if (hits.some((h) => h.action === "already_set")) {
        await chrome.storage.local.remove(PENDING_CELYA_KEY);
        await runRemainingOnTab(tabId, pending.values);
      }
      return;
    }

    await chrome.storage.local.remove(PENDING_CELYA_KEY);
    await runRemainingOnTab(tabId, pending.values);
  } catch {
    await chrome.storage.local.remove(PENDING_CELYA_KEY).catch(() => undefined);
  }
});
