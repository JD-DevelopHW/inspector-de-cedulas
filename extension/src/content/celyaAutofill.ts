/**
 * Script autónomo para autorrellenar Celya (celya.net) sin Playwright ni puerto 9222.
 * No debe importar módulos externos en runtime (requisito de chrome.scripting.executeScript).
 */

export interface CelyaValuesPayload {
  tipoDocumento: string;
  numeroDocumento: string;
  primerNombre: string;
  segundoNombre: string;
  primerApellido: string;
  segundoApellido: string;
  municipioNacimiento: string;
  departamentoNacimiento: string;
  fechaNacimiento: string;
  lugarExpedicion: string;
  fechaExpedicion: string;
  sexo: string;
  telefono: string;
  correo: string;
}

export interface CelyaStepResult {
  found: boolean;
  action: "already_set" | "triggered_lookup" | "not_found";
}

export interface CelyaRemainingStepResult {
  filledCount: number;
  alreadyFilledCount: number;
  noMatchFields: string[];
}

function norm(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9\s./_-]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function formatDateForInput(isoDate: string, el: HTMLInputElement): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate.trim());
  if (!m) return isoDate;
  const [, yyyy, mm, dd] = m;
  if (el.type === "date") return `${yyyy}-${mm}-${dd}`;
  const ph = norm(el.getAttribute("placeholder") || "");
  if (ph.includes("dd/mm")) return `${dd}/${mm}/${yyyy}`;
  if (ph.includes("dd-mm")) return `${dd}-${mm}-${yyyy}`;
  return `${yyyy}-${mm}-${dd}`;
}

function flash(el: HTMLElement, color: string) {
  const prev = el.style.outline;
  el.style.outline = `2px solid ${color}`;
  window.setTimeout(() => {
    el.style.outline = prev;
  }, 1800);
}

function setInputNative(el: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  if (setter) setter.call(el, value);
  else el.value = value;
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  el.dispatchEvent(new Event("blur", { bubbles: true }));
}

function selectSmartOption(
  el: HTMLSelectElement,
  fieldKey: string,
  rawVal: string,
): boolean {
  const options = Array.from(el.options).map((o) => ({
    value: o.value,
    text: (o.textContent || "").trim(),
  }));
  if (options.length === 0) return false;

  const target = norm(rawVal);
  const targetShort = target.replace(/\b(d\.?\s*c\.?|dc)\b/g, "").replace(/\([^)]*\)/g, "").trim();

  let candidates: string[] = [target];
  if (targetShort && targetShort !== target) candidates.push(targetShort);
  // Si viene "medellin antioquia", también probar la primera palabra ("medellin")
  const firstWord = targetShort.split(/\s+/)[0] || "";
  if (firstWord.length >= 4 && !candidates.includes(firstWord)) {
    candidates.push(firstWord);
  }

  if (fieldKey === "tipoDocumento" && (target === "cc" || target === "cedula")) {
    candidates = ["cedula de ciudadania", "cc", "c.c"];
  } else if (fieldKey === "sexo") {
    if (target === "m" || target === "masculino") candidates = ["masculino", "hombre", "m"];
    else if (target === "f" || target === "femenino") candidates = ["femenino", "mujer", "f"];
  }

  let chosen: { value: string; text: string } | undefined;
  for (const cand of candidates) {
    chosen = options.find((o) => {
      if (!o.value && !o.text) return false;
      return norm(o.value) === cand || norm(o.text) === cand;
    });
    if (chosen) break;
  }

  if (!chosen) {
    for (const cand of candidates) {
      if (cand.length < 2 && fieldKey !== "sexo") continue;
      chosen = options.find((o) => o.value && norm(o.text).includes(cand));
      if (chosen) break;
    }
  }

  if (!chosen) return false;

  const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value")?.set;
  if (setter) setter.call(el, chosen.value);
  else el.value = chosen.value;

  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));

  // Notificar a jQuery / Select2 si está activo en Celya
  const jq = (window as unknown as { jQuery?: (el: Element) => { val: (v: string) => { trigger: (ev: string) => void } } }).jQuery;
  if (jq) {
    try {
      jq(el).val(chosen.value).trigger("change");
    } catch {
      // ignore
    }
  }
  return true;
}

function findControl(selectors: string[]): HTMLInputElement | HTMLSelectElement | null {
  for (const sel of selectors) {
    const el = document.querySelector(sel);
    if (el instanceof HTMLInputElement || el instanceof HTMLSelectElement) {
      return el;
    }
  }
  return null;
}

function fillTipoDocumentoStep(tipoDocumento: string): CelyaStepResult {
  const tipoSelect = findControl(["#tipo_documento_id", "select[name='tipo_documento_id']"]);
  if (!(tipoSelect instanceof HTMLSelectElement)) {
    return { found: false, action: "not_found" };
  }
  if (tipoSelect.value.trim()) {
    return { found: true, action: "already_set" };
  }
  const ok = selectSmartOption(tipoSelect, "tipoDocumento", tipoDocumento || "CC");
  return { found: true, action: ok ? "triggered_lookup" : "not_found" };
}

function fillCedulaStep(numeroDocumento: string): CelyaStepResult {
  const cedulaInput = findControl(["#cedula", "input[name='numero_documento']"]);
  if (!(cedulaInput instanceof HTMLInputElement)) {
    return { found: false, action: "not_found" };
  }
  const current = cedulaInput.value.trim();
  if (current === numeroDocumento.trim()) {
    if (document.activeElement === cedulaInput) {
      cedulaInput.blur();
    }
    return { found: true, action: "already_set" };
  }
  cedulaInput.focus();
  setInputNative(cedulaInput, numeroDocumento.trim());
  // Quitar el foco real de #cedula para que un clic posterior del usuario no dispare un blur tardío
  cedulaInput.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
  cedulaInput.blur();
  return { found: true, action: "triggered_lookup" };
}

function fillRemainingStep(values: CelyaValuesPayload): CelyaRemainingStepResult {
  const mapping: Array<{
    key: keyof CelyaValuesPayload;
    selectors: string[];
  }> = [
    { key: "primerNombre", selectors: ["#primer_nombre", "input[name='primer_nombre']"] },
    { key: "segundoNombre", selectors: ["#segundo_nombre", "input[name='segundo_nombre']"] },
    { key: "primerApellido", selectors: ["#primer_apellido", "input[name='primer_apellido']"] },
    { key: "segundoApellido", selectors: ["#segundo_apellido", "input[name='segundo_apellido']"] },
    { key: "municipioNacimiento", selectors: ["#ciudad_nacimiento_id", "select[name='ciudad_nacimiento_id']"] },
    { key: "fechaNacimiento", selectors: ["#fecha_nacimiento", "input[name='fecha_nacimiento']"] },
    { key: "lugarExpedicion", selectors: ["#ciudad_expedicion_id", "select[name='ciudad_expedicion_id']"] },
    { key: "fechaExpedicion", selectors: ["#fecha_expedicion", "input[name='fecha_expedicion']"] },
    { key: "sexo", selectors: ["#genero_id", "select[name='genero_id']"] },
    { key: "telefono", selectors: ["#celular", "input[name='celular']"] },
    { key: "correo", selectors: ["#email", "input[name='email']"] },
  ];

  let filledCount = 0;
  let alreadyFilledCount = 0;
  const noMatchFields: string[] = [];

  for (const item of mapping) {
    const rawVal = (values[item.key] || "").trim();
    if (!rawVal) continue;

    const el = findControl(item.selectors);
    if (!el) continue;

    const existing = el.value.trim();
    if (existing) {
      alreadyFilledCount += 1;
      continue;
    }

    if (el instanceof HTMLSelectElement) {
      const ok = selectSmartOption(el, item.key, rawVal);
      if (ok) {
        filledCount += 1;
        flash(el, "#059669");
      } else {
        noMatchFields.push(item.key);
      }
    } else {
      const finalVal =
        item.key === "fechaNacimiento" || item.key === "fechaExpedicion"
          ? formatDateForInput(rawVal, el)
          : rawVal;
      setInputNative(el, finalVal);
      filledCount += 1;
      flash(el, "#059669");
    }
  }

  if (document.activeElement instanceof HTMLElement) {
    document.activeElement.blur();
  }

  return { filledCount, alreadyFilledCount, noMatchFields };
}

declare global {
  interface Window {
    __celyaFillTipoDocumento?: (tipoDocumento: string) => CelyaStepResult;
    __celyaFillCedula?: (numeroDocumento: string) => CelyaStepResult;
    __celyaFillRemaining?: (values: CelyaValuesPayload) => CelyaRemainingStepResult;
  }
}

window.__celyaFillTipoDocumento = fillTipoDocumentoStep;
window.__celyaFillCedula = fillCedulaStep;
window.__celyaFillRemaining = fillRemainingStep;
