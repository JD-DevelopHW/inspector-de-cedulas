import {
  ExtensionSettings,
  HealthResponse,
  SessionRecord,
  UploadIntentResponse,
} from "./types";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function baseUrl(settings: ExtensionSettings): string {
  return settings.backendUrl.replace(/\/+$/, "");
}

function authHeaders(settings: ExtensionSettings): HeadersInit {
  const headers: Record<string, string> = {};
  if (settings.apiKey.trim()) {
    headers["X-API-Key"] = settings.apiKey.trim();
  }
  return headers;
}

async function parseError(resp: Response): Promise<string> {
  try {
    const data = (await resp.json()) as { detail?: string };
    if (data?.detail) return data.detail;
  } catch {
    // ignore
  }
  return `Error HTTP ${resp.status}`;
}

export async function checkHealth(settings: ExtensionSettings): Promise<HealthResponse> {
  const resp = await fetch(`${baseUrl(settings)}/api/health`);
  if (!resp.ok) throw new ApiError(resp.status, await parseError(resp));
  return (await resp.json()) as HealthResponse;
}

export async function createUploadIntent(settings: ExtensionSettings): Promise<UploadIntentResponse> {
  const resp = await fetch(`${baseUrl(settings)}/api/upload-intents`, {
    method: "POST",
    headers: authHeaders(settings),
  });
  if (!resp.ok) throw new ApiError(resp.status, await parseError(resp));
  return (await resp.json()) as UploadIntentResponse;
}

export async function cancelUploadIntent(settings: ExtensionSettings, token: string): Promise<void> {
  await fetch(`${baseUrl(settings)}/api/upload-intents/${encodeURIComponent(token)}`, {
    method: "DELETE",
    headers: authHeaders(settings),
  }).catch(() => undefined);
}

export async function scanDirectImage(
  settings: ExtensionSettings,
  file: Blob,
  docType: "auto" | "amarilla" | "azul" = "auto",
): Promise<{ session: SessionRecord; processingMs: number }> {
  const fd = new FormData();
  fd.append("image", file, "cedula.jpg");
  fd.append("doc_type", docType);
  const resp = await fetch(`${baseUrl(settings)}/api/scan`, {
    method: "POST",
    headers: authHeaders(settings),
    body: fd,
  });
  if (!resp.ok) throw new ApiError(resp.status, await parseError(resp));
  return (await resp.json()) as { session: SessionRecord; processingMs: number };
}

export async function getSession(settings: ExtensionSettings, sessionId: string): Promise<SessionRecord> {
  const resp = await fetch(`${baseUrl(settings)}/api/sessions/${encodeURIComponent(sessionId)}`, {
    headers: authHeaders(settings),
  });
  if (!resp.ok) throw new ApiError(resp.status, await parseError(resp));
  return (await resp.json()) as SessionRecord;
}

export async function patchSession(
  settings: ExtensionSettings,
  sessionId: string,
  body: {
    identity?: Record<string, string>;
    manual?: Record<string, string>;
    renewTtl?: boolean;
  },
): Promise<SessionRecord> {
  const resp = await fetch(`${baseUrl(settings)}/api/sessions/${encodeURIComponent(sessionId)}`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      ...authHeaders(settings),
    },
    body: JSON.stringify(body),
  });
  if (!resp.ok) throw new ApiError(resp.status, await parseError(resp));
  return (await resp.json()) as SessionRecord;
}

export async function deleteSession(settings: ExtensionSettings, sessionId: string): Promise<void> {
  await fetch(`${baseUrl(settings)}/api/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
    headers: authHeaders(settings),
  }).catch(() => undefined);
}

export interface SseEventHandlers {
  onReady?: () => void;
  onProcessing?: (attempt: number) => void;
  onScanError?: (message: string, attemptsLeft: number) => void;
  onScanCompleted?: (session: SessionRecord, processingMs: number) => void;
  onExpired?: () => void;
  onConnectionError?: (err: Error) => void;
}

/**
 * Suscripción SSE usando fetch + ReadableStream para poder enviar X-API-Key
 * en el encabezado HTTP (evitando exponer la clave en la URL).
 */
export function subscribeUploadIntentEvents(
  settings: ExtensionSettings,
  token: string,
  handlers: SseEventHandlers,
): AbortController {
  const controller = new AbortController();

  (async () => {
    try {
      const resp = await fetch(
        `${baseUrl(settings)}/api/upload-intents/${encodeURIComponent(token)}/events`,
        {
          headers: authHeaders(settings),
          signal: controller.signal,
        },
      );
      if (!resp.ok || !resp.body) {
        handlers.onConnectionError?.(new Error(await parseError(resp)));
        return;
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        let boundaryIdx = buffer.indexOf("\n\n");
        while (boundaryIdx !== -1) {
          const block = buffer.slice(0, boundaryIdx);
          buffer = buffer.slice(boundaryIdx + 2);
          boundaryIdx = buffer.indexOf("\n\n");

          if (!block.trim() || block.startsWith(":")) continue;

          let eventName = "message";
          const dataLines: string[] = [];
          for (const line of block.split("\n")) {
            if (line.startsWith("event:")) {
              eventName = line.slice(6).trim();
            } else if (line.startsWith("data:")) {
              dataLines.push(line.slice(5).trim());
            }
          }

          const rawData = dataLines.join("\n");
          let parsed: Record<string, unknown> = {};
          if (rawData) {
            try {
              parsed = JSON.parse(rawData) as Record<string, unknown>;
            } catch {
              parsed = {};
            }
          }

          if (eventName === "ready") handlers.onReady?.();
          else if (eventName === "processing") {
            handlers.onProcessing?.(Number(parsed.attempt ?? 1));
          } else if (eventName === "scan_error") {
            handlers.onScanError?.(
              String(parsed.message ?? "No se pudo leer la foto."),
              Number(parsed.attemptsLeft ?? 0),
            );
          } else if (eventName === "scan_completed" && parsed.session) {
            handlers.onScanCompleted?.(
              parsed.session as SessionRecord,
              Number(parsed.processingMs ?? 0),
            );
            return;
          } else if (eventName === "expired" || eventName === "cancelled") {
            handlers.onExpired?.();
            return;
          }
        }
      }
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        handlers.onConnectionError?.(err as Error);
      }
    }
  })();

  return controller;
}
