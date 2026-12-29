/**
 * Script autónomo para autorrellenar Addi (preapproval.addi.com) paso a paso.
 * Addi usa React (styled-components) sin atributos id/name en los inputs;
 * localiza cada campo visible por su <label> adyacente, placeholder y type.
 * No debe importar módulos externos en runtime (requisito de chrome.scripting.executeScript).
 */

export interface AddiValuesPayload {
  numeroDocumento: string;
  fechaExpedicion: string;
  fechaNacimiento: string;
  primerNombre: string;
  segundoNombre: string;
  nombresCompletos: string;
  primerApellido: string;
  segundoApellido: string;
  apellidosCompletos: string;
  nombreCompleto: string;
  telefono: string;
  correo: string;
  direccion: string;
  municipioResidencia: string;
  departamentoResidencia: string;
  sexo: string;
}

export interface AddiFillResult {
  filledCount: number;
  alreadyFilledCount: number;
  hasInputs: boolean;
  filledFields: string[];
}

function norm(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9\s./_@-]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function isVisible(el: HTMLElement): boolean {
  const style = window.getComputedStyle(el);
  if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
    return false;
  }
  const rect = el.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}

function flash(el: HTMLElement, color: string) {
  const prev = el.style.outline;
  el.style.outline = `2px solid ${color}`;
  window.setTimeout(() => {
    el.style.outline = prev;
  }, 1800);
}

function formatDateForInput(isoDate: string, el: HTMLInputElement): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate.trim());
  if (!m) return isoDate;
  const [, yyyy, mm, dd] = m;
  if (el.type === "date") return `${yyyy}-${mm}-${dd}`;
  const ph = norm(el.getAttribute("placeholder") || "");
  if (ph.includes("yyyy") || ph.includes("aaaa")) {
    if (ph.startsWith("yyyy") || ph.startsWith("aaaa")) return `${yyyy}-${mm}-${dd}`;
    if (ph.includes("-")) return `${dd}-${mm}-${yyyy}`;
    return `${dd}/${mm}/${yyyy}`;
  }
  return `${dd}/${mm}/${yyyy}`;
}

function setReactInputValue(el: HTMLInputElement, value: string) {
  el.focus();
  const prevValue = el.value;
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  if (setter) setter.call(el, value);
  else el.value = value;

  const tracker = (el as unknown as { _valueTracker?: { setValue: (v: string) => void } })._valueTracker;
  if (tracker) {
    tracker.setValue(prevValue);
  }
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  el.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
  el.blur();
}

function getFieldHint(el: HTMLElement): string {
  const parts: string[] = [];
  const id = el.getAttribute("id");
  if (id) {
    try {
      const lbl = document.querySelector(`label[for="${CSS.escape(id)}"]`);
      if (lbl?.textContent) parts.push(lbl.textContent);
    } catch {
      // ignore
    }
  }
  const closestLabel = el.closest("label");
  if (closestLabel?.textContent) parts.push(closestLabel.textContent);

  // En Addi el <label> suele ser hermano del <input> o estar 1-2 niveles arriba
  let parent: HTMLElement | null = el.parentElement;
  for (let depth = 0; depth < 3 && parent; depth++) {
    const labels = Array.from(parent.querySelectorAll<HTMLLabelElement>("label"));
    for (const lbl of labels) {
      if (lbl.textContent) parts.push(lbl.textContent);
    }
    if (parts.length > 0) break;
    parent = parent.parentElement;
  }

  parts.push(el.getAttribute("aria-label") || "");
  parts.push(el.getAttribute("placeholder") || "");
  parts.push(el.getAttribute("name") || "");
  parts.push(id || "");

  return norm(parts.join(" "));
}

function isBlockedHint(hint: string, el: HTMLInputElement): boolean {
  const t = (el.type || "").toLowerCase();
  if (["password", "hidden", "file", "submit", "button", "reset", "checkbox", "radio"].includes(t)) {
    return true;
  }
  return /\b(otp|codigo|code|verificacion|pin|captcha|recaptcha|password|contrasena|clave)\b/.test(hint);
}

function matchValueForHint(
  hint: string,
  el: HTMLInputElement,
  values: AddiValuesPayload,
): { field: string; value: string } | null {
  const inputType = (el.type || "").toLowerCase();
  const placeholder = norm(el.getAttribute("placeholder") || "");

  if (/\b(fecha.*expedicion|expedicion)\b/.test(hint)) {
    return values.fechaExpedicion
      ? { field: "fechaExpedicion", value: formatDateForInput(values.fechaExpedicion, el) }
      : null;
  }
  if (/\b(fecha.*nacimiento|nacimiento)\b/.test(hint)) {
    return values.fechaNacimiento
      ? { field: "fechaNacimiento", value: formatDateForInput(values.fechaNacimiento, el) }
      : null;
  }
  if (/\b(cedula|documento|identificacion|nuip)\b/.test(hint) || placeholder === "1000219504") {
    return values.numeroDocumento
      ? { field: "numeroDocumento", value: values.numeroDocumento.replace(/\D+/g, "") }
      : null;
  }
  if (/\b(whatsapp|celular|telefono|movil|phone)\b/.test(hint) || inputType === "tel") {
    return values.telefono
      ? { field: "telefono", value: values.telefono.replace(/\D+/g, "") }
      : null;
  }
  if (/\b(correo|email|e-mail)\b/.test(hint) || inputType === "email" || placeholder.includes("@")) {
    return values.correo ? { field: "correo", value: values.correo.trim() } : null;
  }
  if (/\b(primer nombre|1er nombre)\b/.test(hint)) {
    return values.primerNombre ? { field: "primerNombre", value: values.primerNombre } : null;
  }
  if (/\b(segundo nombre|2do nombre)\b/.test(hint)) {
    return values.segundoNombre ? { field: "segundoNombre", value: values.segundoNombre } : null;
  }
  if (/\b(primer apellido|1er apellido)\b/.test(hint)) {
    return values.primerApellido ? { field: "primerApellido", value: values.primerApellido } : null;
  }
  if (/\b(segundo apellido|2do apellido)\b/.test(hint)) {
    return values.segundoApellido ? { field: "segundoApellido", value: values.segundoApellido } : null;
  }
  if (/\b(nombre completo|nombres y apellidos)\b/.test(hint)) {
    return values.nombreCompleto ? { field: "nombreCompleto", value: values.nombreCompleto } : null;
  }
  if (/\bnombres\b/.test(hint)) {
    return values.nombresCompletos ? { field: "nombresCompletos", value: values.nombresCompletos } : null;
  }
  if (/\bapellidos\b/.test(hint)) {
    return values.apellidosCompletos ? { field: "apellidosCompletos", value: values.apellidosCompletos } : null;
  }
  if (/\b(direccion|domicilio|residencia)\b/.test(hint)) {
    return values.direccion ? { field: "direccion", value: values.direccion } : null;
  }
  if (/\b(ciudad|municipio)\b/.test(hint)) {
    return values.municipioResidencia
      ? { field: "municipioResidencia", value: values.municipioResidencia }
      : null;
  }
  if (/\bdepartamento\b/.test(hint)) {
    return values.departamentoResidencia
      ? { field: "departamentoResidencia", value: values.departamentoResidencia }
      : null;
  }
  if (/\b(genero|sexo)\b/.test(hint)) {
    return values.sexo ? { field: "sexo", value: values.sexo } : null;
  }
  return null;
}

function runAddiAutofill(values: AddiValuesPayload): AddiFillResult {
  const inputs = Array.from(document.querySelectorAll<HTMLInputElement>("input")).filter(
    (el) => !el.disabled && !el.readOnly && isVisible(el),
  );

  let filledCount = 0;
  let alreadyFilledCount = 0;
  const filledFields: string[] = [];

  for (const el of inputs) {
    const hint = getFieldHint(el);
    if (!hint || isBlockedHint(hint, el)) continue;

    const matched = matchValueForHint(hint, el, values);
    if (!matched) continue;

    if (el.value.trim()) {
      alreadyFilledCount += 1;
      continue;
    }

    setReactInputValue(el, matched.value);
    flash(el, "#059669");
    filledCount += 1;
    filledFields.push(matched.field);
  }

  return {
    filledCount,
    alreadyFilledCount,
    hasInputs: inputs.length > 0,
    filledFields,
  };
}

declare global {
  interface Window {
    __addiFillStep?: (values: AddiValuesPayload) => AddiFillResult;
  }
}

window.__addiFillStep = runAddiAutofill;
