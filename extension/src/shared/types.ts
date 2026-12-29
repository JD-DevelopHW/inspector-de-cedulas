export type OcrConfidence = "high" | "medium" | "low" | "none";
export type DateCopyFormat = "DD/MM/YYYY" | "YYYY-MM-DD" | "DD-MM-YYYY";

export interface ExtractedIdentity {
  tipoDocumento: string;
  numeroDocumento: string;
  primerApellido: string;
  segundoApellido: string;
  primerNombre: string;
  segundoNombre: string;
  nombresCompletos: string;
  apellidosCompletos: string;
  nombreCompleto: string;
  sexo: string;
  fechaNacimiento: string;
  codigoDepartamentoNacimiento: string;
  codigoMunicipioNacimiento: string;
  departamentoNacimiento: string;
  municipioNacimiento: string;
  tipoSangre: string;
  codAfis: string;
  ficha: string;
  fechaExpedicion: string;
  lugarExpedicion: string;
  expedicionConfidence: OcrConfidence;
  expedicionWarning: string;
  rawWarnings: string[];
}

export interface ManualSessionFields {
  telefono: string;
  correo: string;
  direccion: string;
  departamentoResidencia: string;
  municipioResidencia: string;
  barrio: string;
  actividadEconomica: string;
  empresa: string;
  ingresosMensuales: string;
  montoSolicitado: string;
  plazoMeses: string;
  camposPersonalizados: Record<string, string>;
}

export interface SessionRecord {
  id: string;
  source: "pdf417_co_legacy" | "mrz_co_digital" | "manual";
  createdAt: string;
  expiresAt: string;
  identity: ExtractedIdentity;
  manual: ManualSessionFields;
}

export interface UploadIntentResponse {
  token: string;
  url: string;
  qrSvg: string;
  expiresAt: string | null;
  ttlSeconds: number;
}

export interface HealthResponse {
  status: string;
  lanIp: string;
  port: number;
  ttlMinutes: number;
  uploadTokenTtlSeconds: number;
  ocrEnabled: boolean;
}

export interface ExtensionSettings {
  backendUrl: string;
  apiKey: string;
  dateFormat: DateCopyFormat;
}

export interface CelyaFieldStatus {
  field: string;
  status: string;
  value: string;
  matchedBy: string;
}

export interface CelyaAutofillResponse {
  reloadedAfterCedula: boolean;
  filledCount: number;
  alreadyFilledCount: number;
  items: CelyaFieldStatus[];
}
