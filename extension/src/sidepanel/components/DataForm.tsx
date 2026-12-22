import { useState } from "react";
import { buildSummaryText, formatIsoDate } from "../../shared/formatters";
import {
  DateCopyFormat,
  ExtractedIdentity,
  ManualSessionFields,
  SessionRecord,
} from "../../shared/types";

interface DataFormProps {
  session: SessionRecord;
  dateFormat: DateCopyFormat;
  onDateFormatChange: (fmt: DateCopyFormat) => void;
  onIdentityChange: (key: keyof ExtractedIdentity, value: string) => void;
  onManualChange: (key: keyof ManualSessionFields, value: string) => void;
}

function CopyButton({
  value,
  label = "Copiar",
  variant = "secondary",
  className = "",
}: {
  value: string;
  label?: string;
  variant?: "secondary" | "primary";
  className?: string;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    if (!value) return;
    navigator.clipboard.writeText(value).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1100);
    });
  };

  return (
    <button
      type="button"
      className={`btn btn-sm ${copied ? "btn-copied" : variant === "primary" ? "btn-primary" : "btn-secondary"} ${className}`}
      disabled={!value}
      title={value ? `Copiar: ${value}` : "Sin dato"}
      onClick={handleCopy}
    >
      {copied ? "Copiado ✓" : label}
    </button>
  );
}

export function DataForm({
  session,
  dateFormat,
  onDateFormatChange,
  onIdentityChange,
  onManualChange,
}: DataFormProps) {
  const id = session.identity;
  const man = session.manual;

  const nombres = id.nombresCompletos || [id.primerNombre, id.segundoNombre].filter(Boolean).join(" ");
  const apellidos =
    id.apellidosCompletos || [id.primerApellido, id.segundoApellido].filter(Boolean).join(" ");
  const nombreCompleto = id.nombreCompleto || [nombres, apellidos].filter(Boolean).join(" ");

  const fechaExpFormatted = formatIsoDate(id.fechaExpedicion, dateFormat);
  const fechaNacFormatted = formatIsoDate(id.fechaNacimiento, dateFormat);

  const confBadge =
    id.expedicionConfidence === "high"
      ? { cls: "badge-high", text: "OCR Alta" }
      : id.expedicionConfidence === "medium"
        ? { cls: "badge-medium", text: "Revisar OCR" }
        : id.expedicionConfidence === "low"
          ? { cls: "badge-low", text: "Baja confianza" }
          : { cls: "badge-none", text: "Manual" };

  return (
    <>
      {(id.rawWarnings.length > 0 || id.expedicionWarning) && (
        <div className="alert alert-warn">
          {id.expedicionWarning && <div>• {id.expedicionWarning}</div>}
          {id.rawWarnings.map((w, idx) => (
            <div key={idx}>• {w}</div>
          ))}
        </div>
      )}

      <div className="card">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
          <h2 style={{ margin: 0 }}>Copia rápida</h2>
          <select
            aria-label="Formato al copiar fechas"
            value={dateFormat}
            onChange={(e) => onDateFormatChange(e.target.value as DateCopyFormat)}
            style={{ width: "auto", padding: "3px 6px", fontSize: 11 }}
          >
            <option value="DD/MM/YYYY">Fechas: DD/MM/AAAA</option>
            <option value="YYYY-MM-DD">Fechas: AAAA-MM-DD</option>
            <option value="DD-MM-YYYY">Fechas: DD-MM-AAAA</option>
          </select>
        </div>

        <div className="quick-grid">
          <CopyButton value={id.numeroDocumento} label="Cédula" />
          <CopyButton value={nombres} label="Nombres" />
          <CopyButton value={apellidos} label="Apellidos" />
          <CopyButton value={nombreCompleto} label="Nombre completo" />
          <CopyButton value={fechaExpFormatted} label="Fecha expedición" />
          <CopyButton value={fechaNacFormatted} label="Fecha nacimiento" />
          <CopyButton value={man.telefono} label="Celular" />
          <CopyButton value={man.correo} label="Correo" />
        </div>

        <CopyButton
          value={buildSummaryText(session, dateFormat)}
          label="Copiar resumen completo"
          variant="primary"
          className="quick-full"
        />
      </div>

      <div className="card">
        <h2>Fecha y lugar de expedición</h2>
        <div className="field-grid">
          <div className="field-row">
            <div className="field-label">
              <span>Fecha de expedición ({dateFormat.replace("YYYY", "AAAA")})</span>
              <span className={`badge ${confBadge.cls}`}>{confBadge.text}</span>
            </div>
            <div className="input-wrap">
              <input
                type="date"
                value={id.fechaExpedicion}
                onChange={(e) => onIdentityChange("fechaExpedicion", e.target.value)}
              />
              <CopyButton value={fechaExpFormatted} />
            </div>
          </div>

          <div className="field-row">
            <span className="field-label">Lugar de expedición</span>
            <div className="input-wrap">
              <input
                type="text"
                placeholder="Ej. BOGOTA D.C."
                value={id.lugarExpedicion}
                onChange={(e) => onIdentityChange("lugarExpedicion", e.target.value)}
              />
              <CopyButton value={id.lugarExpedicion} />
            </div>
          </div>
        </div>
      </div>

      <div className="card">
        <h2>Datos de la cédula (PDF417)</h2>
        <div className="field-grid">
          {(
            [
              ["numeroDocumento", "Número de cédula", "text"],
              ["primerNombre", "Primer nombre", "text"],
              ["segundoNombre", "Segundo nombre", "text"],
              ["primerApellido", "Primer apellido", "text"],
              ["segundoApellido", "Segundo apellido", "text"],
              ["fechaNacimiento", `Fecha de nacimiento (${dateFormat.replace("YYYY", "AAAA")})`, "date"],
              ["municipioNacimiento", "Municipio nacimiento", "text"],
              ["departamentoNacimiento", "Departamento nacimiento", "text"],
            ] as Array<[keyof ExtractedIdentity, string, string]>
          ).map(([key, label, inputType]) => {
            const rawVal = String(id[key] ?? "");
            const copyVal = key === "fechaNacimiento" ? fechaNacFormatted : rawVal;
            return (
              <div key={key} className="field-row">
                <span className="field-label">{label}</span>
                <div className="input-wrap">
                  <input
                    type={inputType}
                    value={rawVal}
                    onChange={(e) => onIdentityChange(key, e.target.value)}
                  />
                  <CopyButton value={copyVal} />
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div className="card">
        <h2>Datos adicionales de la consulta</h2>
        <div className="field-grid">
          {(
            [
              ["telefono", "Celular / WhatsApp", "text", "3001234567"],
              ["correo", "Correo electrónico", "email", "cliente@correo.com"],
              ["direccion", "Dirección", "text", "CALLE 123 # 45-67"],
              ["municipioResidencia", "Ciudad residencia", "text", "MEDELLIN"],
              ["departamentoResidencia", "Departamento residencia", "text", "ANTIOQUIA"],
              ["barrio", "Barrio", "text", ""],
            ] as Array<[keyof ManualSessionFields, string, string, string]>
          ).map(([key, label, inputType, placeholder]) => (
            <div key={key} className="field-row">
              <span className="field-label">{label}</span>
              <div className="input-wrap">
                <input
                  type={inputType}
                  placeholder={placeholder}
                  value={String(man[key] ?? "")}
                  onChange={(e) => onManualChange(key, e.target.value)}
                />
                <CopyButton value={String(man[key] ?? "")} />
              </div>
            </div>
          ))}
        </div>
      </div>
    </>
  );
}
