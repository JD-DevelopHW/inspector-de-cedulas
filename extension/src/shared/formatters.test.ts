import { describe, expect, it } from "vitest";
import { buildSummaryText, formatCountdown, formatIsoDate } from "./formatters";
import { SessionRecord } from "./types";

describe("formatters", () => {
  it("formats ISO dates in all supported copy formats", () => {
    expect(formatIsoDate("2015-01-22", "DD/MM/YYYY")).toBe("22/01/2015");
    expect(formatIsoDate("2015-01-22", "DD-MM-YYYY")).toBe("22-01-2015");
    expect(formatIsoDate("2015-01-22", "YYYY-MM-DD")).toBe("2015-01-22");
    expect(formatIsoDate("", "DD/MM/YYYY")).toBe("");
  });

  it("formats countdown timer", () => {
    const now = Date.parse("2026-12-20T12:00:00Z");
    expect(formatCountdown("2026-12-20T12:02:05Z", now)).toBe("02:05");
    expect(formatCountdown("2026-12-20T11:59:00Z", now)).toBe("00:00");
  });

  it("builds a clean summary text omitting empty fields", () => {
    const session: SessionRecord = {
      id: "s1",
      source: "pdf417_co_legacy",
      createdAt: "2026-12-20T12:00:00Z",
      expiresAt: "2026-12-20T12:15:00Z",
      identity: {
        tipoDocumento: "CC",
        numeroDocumento: "1020304050",
        primerApellido: "GOMEZ",
        segundoApellido: "PEÑA",
        primerNombre: "LAURA",
        segundoNombre: "",
        nombresCompletos: "LAURA",
        apellidosCompletos: "GOMEZ PEÑA",
        nombreCompleto: "LAURA GOMEZ PEÑA",
        sexo: "F",
        fechaNacimiento: "1994-03-10",
        codigoDepartamentoNacimiento: "11",
        codigoMunicipioNacimiento: "001",
        departamentoNacimiento: "BOGOTÁ D.C.",
        municipioNacimiento: "BOGOTÁ D.C.",
        tipoSangre: "O+",
        codAfis: "",
        ficha: "",
        fechaExpedicion: "2012-04-24",
        lugarExpedicion: "BOGOTA D.C",
        expedicionConfidence: "high",
        expedicionWarning: "",
        rawWarnings: [],
      },
      manual: {
        telefono: "3001234567",
        correo: "",
        direccion: "",
        departamentoResidencia: "",
        municipioResidencia: "",
        barrio: "",
        actividadEconomica: "",
        empresa: "",
        ingresosMensuales: "",
        montoSolicitado: "",
        plazoMeses: "",
        camposPersonalizados: {},
      },
    };
    const summary = buildSummaryText(session, "DD/MM/YYYY");
    expect(summary).toContain("Documento: CC 1020304050");
    expect(summary).toContain("Fecha de expedición: 24/04/2012");
    expect(summary).toContain("Celular: 3001234567");
    expect(summary).not.toContain("Correo:");
  });
});
