from __future__ import annotations

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


DocumentSource = Literal["pdf417_co_legacy", "mrz_co_digital", "manual"]
OcrConfidence = Literal["high", "medium", "low", "none"]


class ExtractedIdentity(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    tipo_documento: str = Field(default="CC", alias="tipoDocumento")
    numero_documento: str = Field(alias="numeroDocumento")
    primer_apellido: str = Field(default="", alias="primerApellido")
    segundo_apellido: str = Field(default="", alias="segundoApellido")
    primer_nombre: str = Field(default="", alias="primerNombre")
    segundo_nombre: str = Field(default="", alias="segundoNombre")
    nombres_completos: str = Field(default="", alias="nombresCompletos")
    apellidos_completos: str = Field(default="", alias="apellidosCompletos")
    nombre_completo: str = Field(default="", alias="nombreCompleto")
    sexo: str = Field(default="", alias="sexo")
    fecha_nacimiento: str = Field(default="", alias="fechaNacimiento")
    codigo_departamento_nacimiento: str = Field(default="", alias="codigoDepartamentoNacimiento")
    codigo_municipio_nacimiento: str = Field(default="", alias="codigoMunicipioNacimiento")
    departamento_nacimiento: str = Field(default="", alias="departamentoNacimiento")
    municipio_nacimiento: str = Field(default="", alias="municipioNacimiento")
    tipo_sangre: str = Field(default="", alias="tipoSangre")
    cod_afis: str = Field(default="", alias="codAfis")
    ficha: str = Field(default="", alias="ficha")
    fecha_expedicion: str = Field(default="", alias="fechaExpedicion")
    lugar_expedicion: str = Field(default="", alias="lugarExpedicion")
    expedicion_confidence: OcrConfidence = Field(default="none", alias="expedicionConfidence")
    expedicion_warning: str = Field(default="", alias="expedicionWarning")
    raw_warnings: list[str] = Field(default_factory=list, alias="rawWarnings")


class ManualSessionFields(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    telefono: str = Field(default="", alias="telefono")
    correo: str = Field(default="", alias="correo")
    direccion: str = Field(default="", alias="direccion")
    departamento_residencia: str = Field(default="", alias="departamentoResidencia")
    municipio_residencia: str = Field(default="", alias="municipioResidencia")
    barrio: str = Field(default="", alias="barrio")
    actividad_economica: str = Field(default="", alias="actividadEconomica")
    empresa: str = Field(default="", alias="empresa")
    ingresos_mensuales: str = Field(default="", alias="ingresosMensuales")
    monto_solicitado: str = Field(default="", alias="montoSolicitado")
    plazo_meses: str = Field(default="", alias="plazoMeses")
    campos_personalizados: dict[str, str] = Field(default_factory=dict, alias="camposPersonalizados")


class SessionRecord(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    source: DocumentSource
    created_at: datetime = Field(alias="createdAt")
    expires_at: datetime = Field(alias="expiresAt")
    identity: ExtractedIdentity
    manual: ManualSessionFields = Field(default_factory=ManualSessionFields)


class SessionPatchRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    identity: dict[str, str] | None = None
    manual: dict[str, str | dict[str, str]] | None = None
    renew_ttl: bool = Field(default=False, alias="renewTtl")


class UploadIntentResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    token: str
    url: str
    qr_svg: str = Field(alias="qrSvg")
    expires_at: datetime | None = Field(default=None, alias="expiresAt")
    ttl_seconds: int = Field(default=0, alias="ttlSeconds")


class HealthResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    status: str = "ok"
    lan_ip: str = Field(alias="lanIp")
    port: int
    ttl_minutes: int = Field(alias="ttlMinutes")
    upload_token_ttl_seconds: int = Field(alias="uploadTokenTtlSeconds")
    ocr_enabled: bool = Field(alias="ocrEnabled")


class ScanResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    session: SessionRecord
    processing_ms: int = Field(alias="processingMs")
