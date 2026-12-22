import { DateCopyFormat, SessionRecord } from "./types";

export function formatIsoDate(isoDate: string, format: DateCopyFormat): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate.trim());
  if (!m) return isoDate;
  const [, yyyy, mm, dd] = m;
  if (format === "DD/MM/YYYY") return `${dd}/${mm}/${yyyy}`;
  if (format === "DD-MM-YYYY") return `${dd}-${mm}-${yyyy}`;
  return `${yyyy}-${mm}-${dd}`;
}

export function formatCountdown(targetIso: string, nowMs: number = Date.now()): string {
  const diffSec = Math.max(0, Math.floor((new Date(targetIso).getTime() - nowMs) / 1000));
  const mins = Math.floor(diffSec / 60);
  const secs = diffSec % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function buildSummaryText(session: SessionRecord, dateFormat: DateCopyFormat): string {
  const id = session.identity;
  const man = session.manual;
  const lines: string[] = [];

  const push = (label: string, value: string) => {
    const clean = value.trim();
    if (clean) lines.push(`${label}: ${clean}`);
  };

  push("Documento", `${id.tipoDocumento || "CC"} ${id.numeroDocumento}`);
  push("Nombre completo", id.nombreCompleto);
  push("Nombres", id.nombresCompletos || [id.primerNombre, id.segundoNombre].filter(Boolean).join(" "));
  push("Apellidos", id.apellidosCompletos || [id.primerApellido, id.segundoApellido].filter(Boolean).join(" "));
  push("Fecha de expedición", formatIsoDate(id.fechaExpedicion, dateFormat));
  push("Lugar de expedición", id.lugarExpedicion);
  push("Fecha de nacimiento", formatIsoDate(id.fechaNacimiento, dateFormat));
  push("Lugar de nacimiento", [id.municipioNacimiento, id.departamentoNacimiento].filter(Boolean).join(", "));
  push("Celular", man.telefono);
  push("Correo", man.correo);
  push("Dirección", man.direccion);
  push("Ciudad residencia", [man.municipioResidencia, man.departamentoResidencia].filter(Boolean).join(", "));
  push("Barrio", man.barrio);

  return lines.join("\n");
}
