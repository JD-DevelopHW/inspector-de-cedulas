import { DateCopyFormat, ExtensionSettings } from "./types";

const SETTINGS_KEY = "cedulaAutofill.settings";
const SESSION_ID_KEY = "cedulaAutofill.activeSessionId";

export const DEFAULT_SETTINGS: ExtensionSettings = {
  backendUrl: "http://127.0.0.1:8000",
  apiKey: "",
  dateFormat: "DD/MM/YYYY",
};

const VALID_DATE_FORMATS: DateCopyFormat[] = ["DD/MM/YYYY", "YYYY-MM-DD", "DD-MM-YYYY"];

export async function loadSettings(): Promise<ExtensionSettings> {
  const res = await chrome.storage.local.get(SETTINGS_KEY);
  const raw = res[SETTINGS_KEY] as Partial<ExtensionSettings> | undefined;
  const dateFormat = VALID_DATE_FORMATS.includes(raw?.dateFormat as DateCopyFormat)
    ? (raw!.dateFormat as DateCopyFormat)
    : DEFAULT_SETTINGS.dateFormat;
  return {
    backendUrl: raw?.backendUrl?.trim() || DEFAULT_SETTINGS.backendUrl,
    apiKey: raw?.apiKey?.trim() || DEFAULT_SETTINGS.apiKey,
    dateFormat,
  };
}

export async function saveSettings(settings: ExtensionSettings): Promise<void> {
  await chrome.storage.local.set({ [SETTINGS_KEY]: settings });
}

export async function loadActiveSessionId(): Promise<string | null> {
  const res = await chrome.storage.local.get(SESSION_ID_KEY);
  return (res[SESSION_ID_KEY] as string | undefined) || null;
}

export async function saveActiveSessionId(sessionId: string | null): Promise<void> {
  if (!sessionId) {
    await chrome.storage.local.remove(SESSION_ID_KEY);
  } else {
    await chrome.storage.local.set({ [SESSION_ID_KEY]: sessionId });
  }
}
