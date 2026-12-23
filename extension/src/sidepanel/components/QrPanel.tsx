import { useEffect, useRef, useState } from "react";
import {
  cancelUploadIntent,
  createUploadIntent,
  scanDirectImage,
  subscribeUploadIntentEvents,
} from "../../shared/api";
import { formatCountdown } from "../../shared/formatters";
import { ExtensionSettings, SessionRecord, UploadIntentResponse } from "../../shared/types";

interface QrPanelProps {
  settings: ExtensionSettings;
  backendOk: boolean;
  onScanComplete: (session: SessionRecord, processingMs: number) => void;
  onOpenSettings: () => void;
}

export function QrPanel({ settings, backendOk, onScanComplete, onOpenSettings }: QrPanelProps) {
  const [intent, setIntent] = useState<UploadIntentResponse | null>(null);
  const [statusText, setStatusText] = useState("Generando código QR...");
  const [statusKind, setStatusKind] = useState<"idle" | "processing" | "error">("idle");
  const [countdown, setCountdown] = useState("03:00");
  const [uploadingDirect, setUploadingDirect] = useState(false);
  const [directError, setDirectError] = useState("");
  const [docType, setDocType] = useState<"auto" | "amarilla" | "azul">("auto");
  const sseAbortRef = useRef<AbortController | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const cleanupIntent = (token?: string) => {
    sseAbortRef.current?.abort();
    sseAbortRef.current = null;
    if (token) {
      cancelUploadIntent(settings, token).catch(() => undefined);
    }
  };

  const generateQr = async () => {
    if (!backendOk) return;
    if (intent?.token) {
      cleanupIntent(intent.token);
    }
    setStatusKind("idle");
    setStatusText("Generando código QR...");
    try {
      const created = await createUploadIntent(settings);
      setIntent(created);
      setStatusText("Escanea el QR con el celular para enviar la foto del reverso.");
      const controller = subscribeUploadIntentEvents(settings, created.token, {
        onReady: () => {
          setStatusKind("idle");
          setStatusText("Esperando foto del celular...");
        },
        onProcessing: (attempt) => {
          setStatusKind("processing");
          setStatusText(`Analizando foto (intento ${attempt})...`);
        },
        onScanError: (msg, attemptsLeft) => {
          setStatusKind("error");
          setStatusText(`${msg} Puedes reintentar (${attemptsLeft} restantes).`);
        },
        onScanCompleted: (session, ms) => {
          setStatusKind("idle");
          onScanComplete(session, ms);
        },
        onExpired: () => {
          setStatusKind("error");
          setStatusText("El código QR expiró. Genera uno nuevo.");
          setIntent(null);
        },
        onConnectionError: (err) => {
          setStatusKind("error");
          setStatusText(err.message || "Error de conexión SSE.");
        },
      });
      sseAbortRef.current = controller;
    } catch (err) {
      setIntent(null);
      setStatusKind("error");
      setStatusText((err as Error).message || "No se pudo generar el QR.");
    }
  };

  useEffect(() => {
    if (backendOk) {
      generateQr();
    }
    return () => {
      sseAbortRef.current?.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [backendOk, settings.backendUrl, settings.apiKey]);

  useEffect(() => {
    if (!intent?.expiresAt) return;
    setCountdown(formatCountdown(intent.expiresAt));
    const id = window.setInterval(() => {
      setCountdown(formatCountdown(intent.expiresAt));
    }, 1000);
    return () => window.clearInterval(id);
  }, [intent?.expiresAt]);

  const handleDirectFile = async (file: File | Blob | null) => {
    if (!file) return;
    setDirectError("");
    setUploadingDirect(true);
    try {
      const res = await scanDirectImage(settings, file, docType);
      cleanupIntent(intent?.token);
      onScanComplete(res.session, res.processingMs);
    } catch (err) {
      setDirectError((err as Error).message || "No se pudo leer la imagen.");
    } finally {
      setUploadingDirect(false);
    }
  };

  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const items = e.clipboardData?.items;
      if (!items) return;
      for (const item of Array.from(items)) {
        if (item.type.startsWith("image/")) {
          const blob = item.getAsFile();
          if (blob) {
            e.preventDefault();
            handleDirectFile(blob);
            return;
          }
        }
      }
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings]);

  if (!backendOk) {
    return (
      <div className="card">
        <h2>Backend local sin conexión</h2>
        <div className="alert alert-warn" style={{ marginBottom: 8 }}>
          Asegúrate de haber ejecutado <code>iniciar.cmd</code> y de configurar la <b>API Key</b> en Ajustes.
        </div>
        <button className="btn btn-primary" onClick={onOpenSettings}>
          Ir a Ajustes
        </button>
      </div>
    );
  }

  return (
    <>
      <div className="card">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
          <h2 style={{ margin: 0 }}>Escanear desde celular (QR)</h2>
          {intent && <span className="badge badge-high">{countdown}</span>}
        </div>

        <div className="qr-box">
          {intent ? (
            <>
              <div
                className="qr-svg"
                dangerouslySetInnerHTML={{ __html: intent.qrSvg }}
                aria-label="Código QR para subir foto desde el celular"
              />
              <div className="qr-url">{intent.url}</div>
            </>
          ) : (
            <div className="qr-svg">
              <span className="muted">Sin QR activo</span>
            </div>
          )}

          <div
            className={`alert ${
              statusKind === "error"
                ? "alert-err"
                : statusKind === "processing"
                  ? "alert-warn"
                  : "alert-ok"
            }`}
            style={{ width: "100%", textAlign: "center" }}
          >
            {statusText}
          </div>

          <button className="btn btn-secondary" style={{ width: "100%" }} onClick={generateQr}>
            Generar nuevo código QR
          </button>
        </div>
      </div>

      <div className="card">
        <h2>O subir imagen desde este PC</h2>
        <div className="doc-toggle" role="group" aria-label="Tipo de cédula">
          {(
            [
              ["auto", "Auto"],
              ["amarilla", "Amarilla (reverso)"],
              ["azul", "Azul (frente)"],
            ] as const
          ).map(([val, label]) => (
            <button
              key={val}
              type="button"
              className={`btn btn-sm ${docType === val ? "btn-primary" : "btn-secondary"}`}
              style={{ width: "100%" }}
              onClick={() => setDocType(val)}
            >
              {label}
            </button>
          ))}
        </div>
        <div
          className="dropzone"
          onClick={() => fileInputRef.current?.click()}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            const f = e.dataTransfer.files?.[0];
            if (f) handleDirectFile(f);
          }}
        >
          {uploadingDirect
            ? "Analizando PDF417 y fecha de expedición..."
            : "Haz clic, arrastra una foto o pega con Ctrl+V"}
        </div>
        <input
          ref={fileInputRef}
          type="file"
          accept="image/*"
          style={{ display: "none" }}
          onChange={(e) => handleDirectFile(e.target.files?.[0] || null)}
        />
        {directError && (
          <div className="alert alert-err" style={{ marginTop: 8 }}>
            {directError}
          </div>
        )}
      </div>
    </>
  );
}
