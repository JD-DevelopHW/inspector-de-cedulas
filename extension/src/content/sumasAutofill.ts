/**
 * Script autónomo para autorrellenar Sumas Pay (solicitud.sumas.co) paso a paso.
 * Soporta Angular ReactiveForms (formcontrolname), mat-datepicker (DD/MM/YYYY)
 * y mat-select (overlay cdk-overlay-container).
 * No debe importar módulos externos en runtime (requisito de chrome.scripting.executeScript).
 */

export interface SumasValuesPayload {
  numeroDocumento: string;
  fechaNacimiento: string;
  fechaExpedicion: string;
  primerNombre: string;
  segundoNombre: string;
  primerApellido: string;
  segundoApellido: string;
  sexo: string;
  telefono: string;
  correo: string;
  direccion: string;
  municipioResidencia: string;
  departamentoResidencia: string;
}

export interface SumasFillResult {
  filledCount: number;
  alreadyFilledCount: number;
  filledFields: string[];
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

function formatDateDDMMYYYY(isoDate: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate.trim());
  if (!m) return isoDate;
  const [, yyyy, mm, dd] = m;
  return `${dd}/${mm}/${yyyy}`;
}

function isVisible(el: HTMLElement): boolean {
  const style = window.getComputedStyle(el);
  if (style.display === "none" || style.visibility === "hidden") return false;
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

function setAngularInputValue(el: HTMLInputElement, value: string) {
  el.focus();
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  if (setter) setter.call(el, value);
  else el.value = value;
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  el.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
  el.blur();
}

async function selectMatSelectOption(
  matSelect: HTMLElement,
  candidates: string[],
): Promise<boolean> {
  if (matSelect.getAttribute("aria-disabled") === "true") return false;

  // Si ya tiene un valor seleccionado (no tiene la clase mat-mdc-select-empty), no sobrescribir
  if (!matSelect.classList.contains("mat-mdc-select-empty")) {
    const valueText = norm(matSelect.textContent || "");
    if (valueText) return false;
  }

  matSelect.click();
  await new Promise((r) => setTimeout(r, 150));

  const options = Array.from(
    document.querySelectorAll<HTMLElement>(".cdk-overlay-container mat-option, .cdk-overlay-container [role='option']"),
  );
  if (options.length === 0) {
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    return false;
  }

  let chosen: HTMLElement | undefined;
  for (const cand of candidates) {
    chosen = options.find((opt) => norm(opt.textContent || "") === cand);
    if (chosen) break;
  }
  if (!chosen) {
    for (const cand of candidates) {
      if (cand.length < 2) continue;
      chosen = options.find((opt) => norm(opt.textContent || "").includes(cand));
      if (chosen) break;
    }
  }

  if (chosen) {
    chosen.click();
    await new Promise((r) => setTimeout(r, 80));
    return true;
  }

  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  return false;
}

async function runSumasAutofill(values: SumasValuesPayload): Promise<SumasFillResult> {
  const inputRules: Array<{
    label: string;
    selectors: string[];
    value: string;
    isDate?: boolean;
  }> = [
    {
      label: "documento",
      selectors: ["input[formcontrolname='document_number']"],
      value: values.numeroDocumento,
    },
    {
      label: "fechaNacimiento",
      selectors: ["input[formcontrolname='birth_date']"],
      value: values.fechaNacimiento,
      isDate: true,
    },
    {
      label: "fechaExpedicion",
      selectors: ["input[formcontrolname='issue_date']"],
      value: values.fechaExpedicion,
      isDate: true,
    },
    {
      label: "primerNombre",
      selectors: ["input[formcontrolname='first_name']"],
      value: values.primerNombre,
    },
    {
      label: "segundoNombre",
      selectors: ["input[formcontrolname='middle_name']"],
      value: values.segundoNombre,
    },
    {
      label: "primerApellido",
      selectors: ["input[formcontrolname='last_name']"],
      value: values.primerApellido,
    },
    {
      label: "segundoApellido",
      selectors: ["input[formcontrolname='middle_last_name']"],
      value: values.segundoApellido,
    },
    {
      label: "celular",
      selectors: ["input[formcontrolname='cellphone']"],
      value: values.telefono,
    },
    {
      label: "confirmarCelular",
      selectors: ["input[formcontrolname='re_cellphone']"],
      value: values.telefono,
    },
    {
      label: "correo",
      selectors: ["input[formcontrolname='email']"],
      value: values.correo,
    },
    {
      label: "confirmarCorreo",
      selectors: ["input[formcontrolname='re_email']"],
      value: values.correo,
    },
    // Respaldo para pasos siguientes de dirección/residencia si usan nombres estándar
    {
      label: "direccion",
      selectors: ["input[formcontrolname='address']", "input[formcontrolname='residence_address']"],
      value: values.direccion,
    },
  ];

  let filledCount = 0;
  let alreadyFilledCount = 0;
  const filledFields: string[] = [];

  for (const rule of inputRules) {
    const rawVal = (rule.value || "").trim();
    if (!rawVal) continue;

    for (const sel of rule.selectors) {
      const candidates = Array.from(document.querySelectorAll<HTMLInputElement>(sel));
      for (const el of candidates) {
        if (el.disabled || el.readOnly || !isVisible(el)) continue;
        if (el.value.trim()) {
          alreadyFilledCount += 1;
          continue;
        }
        const finalVal = rule.isDate ? formatDateDDMMYYYY(rawVal) : rawVal;
        setAngularInputValue(el, finalVal);
        flash(el, "#059669");
        filledCount += 1;
        filledFields.push(rule.label);
      }
    }
  }

  // Género en Angular Material (<mat-select formcontrolname="gendre">)
  const sexoNorm = norm(values.sexo || "");
  if (sexoNorm) {
    const gendreSelect = document.querySelector<HTMLElement>(
      "mat-select[formcontrolname='gendre'], mat-select[formcontrolname='gender']",
    );
    if (gendreSelect && isVisible(gendreSelect)) {
      const candidates =
        sexoNorm === "m" || sexoNorm === "masculino"
          ? ["masculino", "hombre", "m"]
          : sexoNorm === "f" || sexoNorm === "femenino"
            ? ["femenino", "mujer", "f"]
            : [sexoNorm];
      const ok = await selectMatSelectOption(gendreSelect, candidates);
      if (ok) {
        flash(gendreSelect, "#059669");
        filledCount += 1;
        filledFields.push("genero");
      }
    }
  }

  return { filledCount, alreadyFilledCount, filledFields };
}

declare global {
  interface Window {
    __sumasFillStep?: (values: SumasValuesPayload) => Promise<SumasFillResult>;
  }
}

window.__sumasFillStep = runSumasAutofill;
