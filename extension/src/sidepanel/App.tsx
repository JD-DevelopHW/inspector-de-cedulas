import { useEffect, useRef, useState } from "react";
import {
  checkHealth,
  deleteSession,
  getSession,
  patchSession,
} from "../shared/api";
import { formatCountdown } from "../shared/formatters";
import {
  DEFAULT_SETTINGS,
  loadActiveSessionId,
  loadSettings,
  saveActiveSessionId,
  saveSettings,
} from "../shared/storage";
import {
  DateCopyFormat,
  ExtensionSettings,
  ExtractedIdentity,
  ManualSessionFields,
  SessionRecord,
} from "../shared/types";
import { QrPanel } from "./components/QrPanel";
import { DataForm } from "./components/DataForm";

type TabKey = "qr" | "data" | "settings";

export function App() {
  const [tab, setTab] = useState<TabKey>("qr");
  const [settings, setSettings] = useState<ExtensionSettings>(DEFAULT_SETTINGS);
  const [settingsDraft, setSettingsDraft] = useState<ExtensionSettings>(DEFAULT_SETTINGS);
  const [backendOk, setBackendOk] = useState(false);
  const [lanInfo, setLanInfo] = useState("");
  const [session, setSession] = useState<SessionRecord | null>(null);
  const [ttlDisplay, setTtlDisplay] = useState("");
  const [notice, setNotice] = useState("");

  const patchTimerRef = useRef<number | null>(null);
  const pendingPatchRef = useRef<{ identity: Record<string, string>; manual: Record<string, string> }>({
    identity: {},
    manual: {},
  });

  const syncWithBackend = async (cfg: ExtensionSettings) => {
    try {
      const health = await checkHealth(cfg);
      setBackendOk(true);
      setLanInfo(`${health.lanIp}:${health.port}`);

      const savedSid = await loadActiveSessionId();
      if (savedSid && cfg.apiKey) {
        const existing = await getSession(cfg, savedSid).catch(() => null);
        if (existing) {
          setSession(existing);
          setTab("data");
        } else {
          await saveActiveSessionId(null);
        }
      }
    } catch {
      setBackendOk(false);
    }
  };

  useEffect(() => {
    (async () => {
      const cfg = await loadSettings();
      setSettings(cfg);
      setSettingsDraft(cfg);
      await syncWithBackend(cfg);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!session?.expiresAt) {
      setTtlDisplay("");
      return;
    }
    setTtlDisplay(formatCountdown(session.expiresAt));
    const id = window.setInterval(() => {
      const text = formatCountdown(session.expiresAt);
      setTtlDisplay(text);
      if (text === "00:00") {
        setSession(null);
        saveActiveSessionId(null).catch(() => undefined);
        setTab("qr");
        setNotice("La sesión del cliente expiró y fue borrada de memoria.");
      }
    }, 1000);
    return () => window.clearInterval(id);
  }, [session?.expiresAt]);

  const schedulePatch = (kind: "identity" | "manual", key: string, value: string) => {
    if (!session) return;
    pendingPatchRef.current[kind][key] = value;
    if (patchTimerRef.current) window.clearTimeout(patchTimerRef.current);
    const sid = session.id;
    patchTimerRef.current = window.setTimeout(async () => {
      const payload = {
        identity: { ...pendingPatchRef.current.identity },
        manual: { ...pendingPatchRef.current.manual },
      };
      pendingPatchRef.current = { identity: {}, manual: {} };
      try {
        const updated = await patchSession(settings, sid, payload);
        setSession(updated);
      } catch {
        // Sesión pudo haber expirado
      }
    }, 450);
  };

  const handleScanComplete = async (rec: SessionRecord, processingMs: number) => {
    setSession(rec);
    await saveActiveSessionId(rec.id);
    setNotice(`Cédula leída en ${processingMs} ms`);
    setTab("data");
  };

  const handleIdentityChange = (key: keyof ExtractedIdentity, value: string) => {
    setSession((prev) => {
      if (!prev) return null;
      const nextId: ExtractedIdentity = { ...prev.identity, [key]: value };
      nextId.nombresCompletos = [nextId.primerNombre, nextId.segundoNombre]
        .filter(Boolean)
        .join(" ");
      nextId.apellidosCompletos = [nextId.primerApellido, nextId.segundoApellido]
        .filter(Boolean)
        .join(" ");
      nextId.nombreCompleto = [nextId.nombresCompletos, nextId.apellidosCompletos]
        .filter(Boolean)
        .join(" ");
      return { ...prev, identity: nextId };
    });
    schedulePatch("identity", String(key), value);
  };

  const handleManualChange = (key: keyof ManualSessionFields, value: string) => {
    setSession((prev) =>
      prev
        ? {
            ...prev,
            manual: { ...prev.manual, [key]: value },
          }
        : null,
    );
    schedulePatch("manual", String(key), value);
  };

  const handleDateFormatChange = async (fmt: DateCopyFormat) => {
    const next = { ...settings, dateFormat: fmt };
    setSettings(next);
    setSettingsDraft(next);
    await saveSettings(next);
  };

  const handleClearSession = async () => {
    if (session) {
      await deleteSession(settings, session.id);
    }
    setSession(null);
    setNotice("Datos borrados de memoria. Listo para el siguiente cliente.");
    await saveActiveSessionId(null);
    setTab("qr");
  };

  const handleRenewTtl = async () => {
    if (!session) return;
    const updated = await patchSession(settings, session.id, { renewTtl: true }).catch(() => null);
    if (updated) {
      setSession(updated);
      setNotice("Tiempo de sesión renovado.");
    }
  };

  const handleSaveSettings = async () => {
    const clean: ExtensionSettings = {
      backendUrl: settingsDraft.backendUrl.trim().replace(/\/+$/, "") || DEFAULT_SETTINGS.backendUrl,
      apiKey: settingsDraft.apiKey.trim(),
      dateFormat: settingsDraft.dateFormat,
    };
    setSettings(clean);
    await saveSettings(clean);
    await syncWithBackend(clean);
    setNotice("Ajustes guardados.");
  };

  return (
    <div className="app">
      <header className="topbar">
        <h1>Analizador de Cédulas</h1>
        <span style={{ fontSize: 11, opacity: 0.9 }}>
          <span className={`status-dot ${backendOk ? "ok" : "err"}`} />
          {backendOk ? lanInfo || "Conectado" : "Desconectado"}
        </span>
      </header>

      {session && (
        <div className="session-banner">
          <div style={{ minWidth: 0 }}>
            <div className="session-name">{session.identity.nombreCompleto || "Cliente activo"}</div>
            <div className="session-sub">
              CC {session.identity.numeroDocumento} · Expira en {ttlDisplay}
            </div>
          </div>
          <div className="row" style={{ flexShrink: 0 }}>
            <button className="btn btn-secondary btn-sm" onClick={handleRenewTtl}>
              +TTL
            </button>
            <button className="btn btn-danger btn-sm" onClick={handleClearSession}>
              Limpiar
            </button>
          </div>
        </div>
      )}

      <nav className="tabs">
        <button className={`tab ${tab === "qr" ? "active" : ""}`} onClick={() => setTab("qr")}>
          Escanear QR
        </button>
        <button className={`tab ${tab === "data" ? "active" : ""}`} onClick={() => setTab("data")}>
          Datos
        </button>
        <button
          className={`tab ${tab === "settings" ? "active" : ""}`}
          onClick={() => setTab("settings")}
        >
          Ajustes
        </button>
      </nav>

      <main className="content">
        {notice && (
          <div className="alert alert-ok row" style={{ justifyContent: "space-between" }}>
            <span>{notice}</span>
            <button
              className="btn btn-secondary btn-sm"
              onClick={() => setNotice("")}
              style={{ padding: "2px 6px" }}
            >
              ×
            </button>
          </div>
        )}

        {tab === "qr" && (
          <QrPanel
            settings={settings}
            backendOk={backendOk}
            onScanComplete={handleScanComplete}
            onOpenSettings={() => setTab("settings")}
          />
        )}

        {tab === "data" && (
          <>
            {!session ? (
              <div className="card">
                <p className="muted" style={{ margin: 0 }}>
                  Aún no hay una cédula cargada. Escanea el código QR desde el celular o sube una imagen en la pestaña <b>Escanear QR</b>.
                </p>
              </div>
            ) : (
              <DataForm
                session={session}
                dateFormat={settings.dateFormat}
                onDateFormatChange={handleDateFormatChange}
                onIdentityChange={handleIdentityChange}
                onManualChange={handleManualChange}
              />
            )}
          </>
        )}

        {tab === "settings" && (
          <div className="card">
            <h2>Conexión al backend local</h2>
            <div className="field-grid">
              <div className="field-row">
                <span className="field-label">URL del servidor local</span>
                <input
                  type="text"
                  value={settingsDraft.backendUrl}
                  onChange={(e) =>
                    setSettingsDraft({ ...settingsDraft, backendUrl: e.target.value })
                  }
                />
              </div>
              <div className="field-row">
                <span className="field-label">API Key (mostrada en consola de iniciar.cmd)</span>
                <input
                  type="password"
                  placeholder="Pega la API Key del backend"
                  value={settingsDraft.apiKey}
                  onChange={(e) => setSettingsDraft({ ...settingsDraft, apiKey: e.target.value })}
                />
              </div>
              <div className="field-row">
                <span className="field-label">Formato predeterminado al copiar fechas</span>
                <select
                  value={settingsDraft.dateFormat}
                  onChange={(e) =>
                    setSettingsDraft({
                      ...settingsDraft,
                      dateFormat: e.target.value as DateCopyFormat,
                    })
                  }
                >
                  <option value="DD/MM/YYYY">DD/MM/AAAA</option>
                  <option value="YYYY-MM-DD">AAAA-MM-DD</option>
                  <option value="DD-MM-YYYY">DD-MM-AAAA</option>
                </select>
              </div>
              <button className="btn btn-primary" onClick={handleSaveSettings}>
                Guardar y probar conexión
              </button>
              <p className="muted" style={{ margin: 0 }}>
                Privacidad: las fotos se procesan solo en RAM del PC y expiran automáticamente. Esta extensión no accede ni modifica ninguna página web.
              </p>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
