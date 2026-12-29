import { useEffect, useRef, useState } from "react";
import {
  checkHealth,
  deleteSession,
  getSession,
  patchSession,
} from "../shared/api";
import type {
  CelyaRemainingStepResult,
  CelyaStepResult,
  CelyaValuesPayload,
} from "../content/celyaAutofill";
import type { SumasFillResult, SumasValuesPayload } from "../content/sumasAutofill";
import type {
  LlevaloYaFillResult,
  LlevaloYaValuesPayload,
} from "../content/llevaloYaAutofill";
import type { AddiFillResult, AddiValuesPayload } from "../content/addiAutofill";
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
  const [celyaBusy, setCelyaBusy] = useState(false);
  const [sumasBusy, setSumasBusy] = useState(false);
  const [llevaloYaBusy, setLlevaloYaBusy] = useState(false);
  const [addiBusy, setAddiBusy] = useState(false);
  const [celyaError, setCelyaError] = useState("");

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

    const onStorageChanged = (
      changes: Record<string, chrome.storage.StorageChange>,
      area: string,
    ) => {
      if (area === "local" && changes["cedulaAutofill.lastCelyaReport"]?.newValue) {
        const rep = changes["cedulaAutofill.lastCelyaReport"].newValue as {
          filledCount: number;
          alreadyFilledCount: number;
        };
        setCelyaBusy(false);
        setNotice(
          `Celya (tras recarga): ${rep.filledCount} campos llenados, ${rep.alreadyFilledCount} ya venían llenos.`,
        );
      }
    };
    chrome.storage.onChanged.addListener(onStorageChanged);
    return () => chrome.storage.onChanged.removeListener(onStorageChanged);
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
    setCelyaError("");
    setNotice("Datos borrados de memoria. Listo para el siguiente cliente.");
    await saveActiveSessionId(null);
    setTab("qr");
  };

  const handleCelyaAutofill = async () => {
    if (!session) return;
    setCelyaError("");
    setCelyaBusy(true);
    try {
      const [tabInfo] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tabInfo?.id || !tabInfo.url) {
        setCelyaError("No se encontró una pestaña web activa.");
        setCelyaBusy(false);
        return;
      }

      const parsedUrl = new URL(tabInfo.url);
      if (parsedUrl.protocol !== "http:" && parsedUrl.protocol !== "https:") {
        setCelyaError("Abre primero la página de Celya en la pestaña activa.");
        setCelyaBusy(false);
        return;
      }

      const originPattern = `${parsedUrl.protocol}//${parsedUrl.hostname}/*`;
      const hasPerm = await chrome.permissions.contains({ origins: [originPattern] });
      if (!hasPerm) {
        const granted = await chrome.permissions.request({ origins: [originPattern] });
        if (!granted) {
          setCelyaError(`Permiso denegado para ${parsedUrl.hostname}.`);
          setCelyaBusy(false);
          return;
        }
      }

      const values: CelyaValuesPayload = {
        tipoDocumento: session.identity.tipoDocumento || "CC",
        numeroDocumento: session.identity.numeroDocumento,
        primerNombre: session.identity.primerNombre,
        segundoNombre: session.identity.segundoNombre,
        primerApellido: session.identity.primerApellido,
        segundoApellido: session.identity.segundoApellido,
        municipioNacimiento: session.identity.municipioNacimiento,
        departamentoNacimiento: session.identity.departamentoNacimiento,
        fechaNacimiento: session.identity.fechaNacimiento,
        lugarExpedicion: session.identity.lugarExpedicion,
        fechaExpedicion: session.identity.fechaExpedicion,
        sexo: session.identity.sexo,
        telefono: session.manual.telefono,
        correo: session.manual.correo,
      };

      await chrome.scripting.executeScript({
        target: { tabId: tabInfo.id, allFrames: true },
        files: ["celyaAutofill.js"],
      });

      const runRemaining = async () => {
        const remRes = await chrome.scripting.executeScript({
          target: { tabId: tabInfo.id!, allFrames: true },
          func: (v: CelyaValuesPayload) =>
            window.__celyaFillRemaining ? window.__celyaFillRemaining(v) : null,
          args: [values],
        });
        let filledCount = 0;
        let alreadyFilledCount = 0;
        for (const r of remRes) {
          const res = r.result as CelyaRemainingStepResult | null;
          if (!res) continue;
          filledCount += res.filledCount;
          alreadyFilledCount += res.alreadyFilledCount;
        }
        setNotice(`Celya: ${filledCount} campos llenados, ${alreadyFilledCount} ya venían llenos.`);
        setCelyaBusy(false);
      };

      const runCedulaStep = async () => {
        await chrome.storage.local.set({
          "cedulaAutofill.pendingCelya": {
            tabId: tabInfo.id,
            stage: "fill_remaining",
            values,
            expiresAt: Date.now() + 15000,
          },
        });

        const cedulaRes = await chrome.scripting.executeScript({
          target: { tabId: tabInfo.id!, allFrames: true },
          func: (doc: string) => (window.__celyaFillCedula ? window.__celyaFillCedula(doc) : null),
          args: [values.numeroDocumento],
        });

        const hits = cedulaRes
          .map((r) => r.result as CelyaStepResult | null)
          .filter((r): r is CelyaStepResult => r !== null && r.found);

        if (hits.length === 0) {
          await chrome.storage.local.remove("cedulaAutofill.pendingCelya");
          setCelyaError("No se encontró el campo de cédula (#cedula) en esta pestaña.");
          setCelyaBusy(false);
          return;
        }

        if (hits.some((h) => h.action === "already_set")) {
          await chrome.storage.local.remove("cedulaAutofill.pendingCelya");
          await runRemaining();
          return;
        }

        // Respaldo por si Celya consulta por AJAX sin recargar la página
        const targetTabId = tabInfo.id!;
        window.setTimeout(async () => {
          const pendingCheck = await chrome.storage.local.get("cedulaAutofill.pendingCelya");
          const p = pendingCheck["cedulaAutofill.pendingCelya"] as { stage?: string } | undefined;
          if (!p || p.stage !== "fill_remaining") return;
          await chrome.storage.local.remove("cedulaAutofill.pendingCelya");
          try {
            await chrome.scripting.executeScript({
              target: { tabId: targetTabId, allFrames: true },
              files: ["celyaAutofill.js"],
            });
            await runRemaining();
          } catch {
            setCelyaBusy(false);
          }
        }, 2500);
      };

      // Paso 1: seleccionar tipo de documento primero (puede recargar la página)
      await chrome.storage.local.set({
        "cedulaAutofill.pendingCelya": {
          tabId: tabInfo.id,
          stage: "fill_cedula",
          values,
          expiresAt: Date.now() + 15000,
        },
      });

      const tipoRes = await chrome.scripting.executeScript({
        target: { tabId: tabInfo.id, allFrames: true },
        func: (td: string) =>
          window.__celyaFillTipoDocumento ? window.__celyaFillTipoDocumento(td) : null,
        args: [values.tipoDocumento],
      });

      const tipoHits = tipoRes
        .map((r) => r.result as CelyaStepResult | null)
        .filter((r): r is CelyaStepResult => r !== null && r.found);

      if (tipoHits.some((h) => h.action === "triggered_lookup")) {
        // Si cambiar tipo de documento no recargó en 900ms, seguimos directo a cédula
        window.setTimeout(async () => {
          const pendingCheck = await chrome.storage.local.get("cedulaAutofill.pendingCelya");
          const p = pendingCheck["cedulaAutofill.pendingCelya"] as { stage?: string } | undefined;
          if (!p || p.stage !== "fill_cedula") return;
          await runCedulaStep();
        }, 900);
        return;
      }

      // Tipo de documento ya estaba seleccionado o no existe -> ir directo a cédula
      await runCedulaStep();
    } catch (err) {
      await chrome.storage.local.remove("cedulaAutofill.pendingCelya").catch(() => undefined);
      setCelyaError((err as Error).message || "No se pudo rellenar Celya.");
      setCelyaBusy(false);
    }
  };

  const handleSumasAutofill = async () => {
    if (!session) return;
    setCelyaError("");
    setSumasBusy(true);
    try {
      const [tabInfo] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tabInfo?.id || !tabInfo.url) {
        setCelyaError("No se encontró una pestaña web activa.");
        return;
      }

      const parsedUrl = new URL(tabInfo.url);
      if (parsedUrl.protocol !== "http:" && parsedUrl.protocol !== "https:") {
        setCelyaError("Abre primero la página de Sumas Pay en la pestaña activa.");
        return;
      }

      const originPattern = `${parsedUrl.protocol}//${parsedUrl.hostname}/*`;
      const hasPerm = await chrome.permissions.contains({ origins: [originPattern] });
      if (!hasPerm) {
        const granted = await chrome.permissions.request({ origins: [originPattern] });
        if (!granted) {
          setCelyaError(`Permiso denegado para ${parsedUrl.hostname}.`);
          return;
        }
      }

      const values: SumasValuesPayload = {
        numeroDocumento: session.identity.numeroDocumento,
        fechaNacimiento: session.identity.fechaNacimiento,
        fechaExpedicion: session.identity.fechaExpedicion,
        primerNombre: session.identity.primerNombre,
        segundoNombre: session.identity.segundoNombre,
        primerApellido: session.identity.primerApellido,
        segundoApellido: session.identity.segundoApellido,
        sexo: session.identity.sexo,
        telefono: session.manual.telefono,
        correo: session.manual.correo,
        direccion: session.manual.direccion,
        municipioResidencia: session.manual.municipioResidencia,
        departamentoResidencia: session.manual.departamentoResidencia,
      };

      await chrome.scripting.executeScript({
        target: { tabId: tabInfo.id, allFrames: false },
        files: ["sumasAutofill.js"],
      });

      const results = await chrome.scripting.executeScript({
        target: { tabId: tabInfo.id, allFrames: false },
        func: (v: SumasValuesPayload) =>
          window.__sumasFillStep ? window.__sumasFillStep(v) : null,
        args: [values],
      });

      const res = results[0]?.result as SumasFillResult | null;
      if (!res) {
        setCelyaError("No se pudo ejecutar el relleno en esta pestaña.");
        return;
      }
      setNotice(
        `Sumas Pay: ${res.filledCount} campos llenados${res.alreadyFilledCount > 0 ? `, ${res.alreadyFilledCount} ya venían llenos` : ""}.`,
      );
    } catch (err) {
      setCelyaError((err as Error).message || "No se pudo rellenar Sumas Pay.");
    } finally {
      setSumasBusy(false);
    }
  };

  const handleLlevaloYaAutofill = async () => {
    if (!session) return;
    setCelyaError("");
    setLlevaloYaBusy(true);
    try {
      const [tabInfo] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tabInfo?.id || !tabInfo.url) {
        setCelyaError("No se encontró una pestaña web activa.");
        return;
      }

      const parsedUrl = new URL(tabInfo.url);
      if (parsedUrl.protocol !== "http:" && parsedUrl.protocol !== "https:") {
        setCelyaError("Abre primero la página de LlévaloYa en la pestaña activa.");
        return;
      }

      const originPattern = `${parsedUrl.protocol}//${parsedUrl.hostname}/*`;
      const values: LlevaloYaValuesPayload = {
        tipoDocumento: session.identity.tipoDocumento || "CC",
        numeroDocumento: session.identity.numeroDocumento,
        primerNombre: session.identity.primerNombre,
        primerApellido: session.identity.primerApellido,
        fechaExpedicion: session.identity.fechaExpedicion,
        telefono: session.manual.telefono,
        correo: session.manual.correo,
        departamentoResidencia: session.manual.departamentoResidencia,
        sexo: session.identity.sexo,
      };

      const injectAndFill = async () => {
        await chrome.scripting.executeScript({
          target: { tabId: tabInfo.id!, allFrames: true },
          files: ["llevaloYaAutofill.js"],
        });
        return await chrome.scripting.executeScript({
          target: { tabId: tabInfo.id!, allFrames: true },
          func: (v: LlevaloYaValuesPayload) =>
            window.__llevaloYaFill ? window.__llevaloYaFill(v) : null,
          args: [values],
        });
      };

      let results;
      try {
        results = await injectAndFill();
      } catch {
        const hasPerm = await chrome.permissions.contains({ origins: [originPattern] });
        if (!hasPerm) {
          const granted = await chrome.permissions.request({ origins: [originPattern] });
          if (!granted) {
            setCelyaError(`Permiso denegado para ${parsedUrl.hostname}.`);
            return;
          }
        }
        results = await injectAndFill();
      }
      let filledCount = 0;
      let alreadyFilledCount = 0;
      for (const r of results) {
        const res = r.result as LlevaloYaFillResult | null;
        if (!res) continue;
        filledCount += res.filledCount;
        alreadyFilledCount += res.alreadyFilledCount;
      }

      setNotice(
        `LlévaloYa: ${filledCount} campos llenados${alreadyFilledCount > 0 ? `, ${alreadyFilledCount} ya venían llenos` : ""}.`,
      );
    } catch (err) {
      setCelyaError((err as Error).message || "No se pudo rellenar LlévaloYa.");
    } finally {
      setLlevaloYaBusy(false);
    }
  };

  const handleAddiAutofill = async () => {
    if (!session) return;
    setCelyaError("");
    setAddiBusy(true);
    try {
      const [tabInfo] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tabInfo?.id || !tabInfo.url) {
        setCelyaError("No se encontró una pestaña web activa.");
        return;
      }

      const parsedUrl = new URL(tabInfo.url);
      if (parsedUrl.protocol !== "http:" && parsedUrl.protocol !== "https:") {
        setCelyaError("Abre primero la página de Addi en la pestaña activa.");
        return;
      }

      const originPattern = `${parsedUrl.protocol}//${parsedUrl.hostname}/*`;
      const id = session.identity;
      const nombresCompletos =
        id.nombresCompletos || [id.primerNombre, id.segundoNombre].filter(Boolean).join(" ");
      const apellidosCompletos =
        id.apellidosCompletos || [id.primerApellido, id.segundoApellido].filter(Boolean).join(" ");
      const nombreCompleto =
        id.nombreCompleto || [nombresCompletos, apellidosCompletos].filter(Boolean).join(" ");

      const values: AddiValuesPayload = {
        numeroDocumento: id.numeroDocumento,
        fechaExpedicion: id.fechaExpedicion,
        fechaNacimiento: id.fechaNacimiento,
        primerNombre: id.primerNombre,
        segundoNombre: id.segundoNombre,
        nombresCompletos,
        primerApellido: id.primerApellido,
        segundoApellido: id.segundoApellido,
        apellidosCompletos,
        nombreCompleto,
        telefono: session.manual.telefono,
        correo: session.manual.correo,
        direccion: session.manual.direccion,
        municipioResidencia: session.manual.municipioResidencia,
        departamentoResidencia: session.manual.departamentoResidencia,
        sexo: id.sexo,
      };

      const injectAndFill = async () => {
        await chrome.scripting.executeScript({
          target: { tabId: tabInfo.id!, allFrames: false },
          files: ["addiAutofill.js"],
        });
        return await chrome.scripting.executeScript({
          target: { tabId: tabInfo.id!, allFrames: false },
          func: (v: AddiValuesPayload) => (window.__addiFillStep ? window.__addiFillStep(v) : null),
          args: [values],
        });
      };

      let results;
      try {
        results = await injectAndFill();
      } catch {
        const hasPerm = await chrome.permissions.contains({ origins: [originPattern] });
        if (!hasPerm) {
          const granted = await chrome.permissions.request({ origins: [originPattern] });
          if (!granted) {
            setCelyaError(`Permiso denegado para ${parsedUrl.hostname}.`);
            return;
          }
        }
        results = await injectAndFill();
      }

      const res = results[0]?.result as AddiFillResult | null;
      if (!res) {
        setCelyaError("No se pudo ejecutar el relleno en esta pestaña.");
        return;
      }
      if (!res.hasInputs) {
        setCelyaError("Pulsa 'Pedir un cupo' o 'Ya soy cliente' en Addi antes de rellenar.");
        return;
      }
      setNotice(
        `Addi: ${res.filledCount} campos llenados${res.alreadyFilledCount > 0 ? `, ${res.alreadyFilledCount} ya venían llenos` : ""}.`,
      );
    } catch (err) {
      setCelyaError((err as Error).message || "No se pudo rellenar Addi.");
    } finally {
      setAddiBusy(false);
    }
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
              <>
                <div className="card">
                  <h2>Autorrellenar portales</h2>
                  <div className="field-grid">
                    <button
                      type="button"
                      className="btn-financiera btn-celya"
                      disabled={celyaBusy || sumasBusy || llevaloYaBusy || addiBusy}
                      onClick={handleCelyaAutofill}
                    >
                      <span className="btn-financiera-title">
                        {celyaBusy ? "Celya · Llenando..." : "Celya"}
                      </span>
                      <span className="btn-financiera-desc">
                        Selecciona tipo de doc, consulta cédula tras recarga y llena campos vacíos.
                      </span>
                    </button>
                    <button
                      type="button"
                      className="btn-financiera btn-sumas"
                      disabled={celyaBusy || sumasBusy || llevaloYaBusy || addiBusy}
                      onClick={handleSumasAutofill}
                    >
                      <span className="btn-financiera-title">
                        {sumasBusy ? "Sumas Pay · Llenando..." : "Sumas Pay"}
                      </span>
                      <span className="btn-financiera-desc">
                        Completa los campos del paso visible en pantalla sin tocar el captcha.
                      </span>
                    </button>
                    <button
                      type="button"
                      className="btn-financiera btn-llevaloya"
                      disabled={celyaBusy || sumasBusy || llevaloYaBusy || addiBusy}
                      onClick={handleLlevaloYaAutofill}
                    >
                      <span className="btn-financiera-title">
                        {llevaloYaBusy ? "LlévaloYa · Llenando..." : "LlévaloYa"}
                      </span>
                      <span className="btn-financiera-desc">
                        Rellena datos personales, expedición, departamento y género sin enviar.
                      </span>
                    </button>
                    <button
                      type="button"
                      className="btn-financiera btn-addi"
                      disabled={celyaBusy || sumasBusy || llevaloYaBusy || addiBusy}
                      onClick={handleAddiAutofill}
                    >
                      <span className="btn-financiera-title">
                        {addiBusy ? "Addi · Llenando..." : "Addi"}
                      </span>
                      <span className="btn-financiera-desc">
                        Rellena el campo visible de cada paso en preapproval.addi.com sin enviar.
                      </span>
                    </button>
                  </div>
                  {celyaError && (
                    <div className="alert alert-err" style={{ marginTop: 8 }}>
                      {celyaError}
                    </div>
                  )}
                </div>

                <DataForm
                  session={session}
                  dateFormat={settings.dateFormat}
                  onDateFormatChange={handleDateFormatChange}
                  onIdentityChange={handleIdentityChange}
                  onManualChange={handleManualChange}
                />
              </>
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
