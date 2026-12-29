/**
 * Script autónomo para autorrellenar LlévaloYa (React + Tailwind + react-select).
 * Localiza los campos por sus <label> visibles y placeholders reales, sin depender de id/name.
 * No debe importar módulos externos en runtime (requisito de chrome.scripting.executeScript).
 */

export interface LlevaloYaValuesPayload {
  tipoDocumento: string;
  numeroDocumento: string;
  primerNombre: string;
  primerApellido: string;
  fechaExpedicion: string;
  telefono: string;
  correo: string;
  departamentoResidencia: string;
  sexo: string;
}

export interface LlevaloYaFillResult {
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

function formatDateYYYYMMDD(isoDate: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate.trim());
  if (!m) return isoDate;
  return `${m[1]}-${m[2]}-${m[3]}`;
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

function setReactInputValue(el: HTMLInputElement, value: string, keepFocus: boolean = false) {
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
  if (!keepFocus) {
    el.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
    el.blur();
  }
}

/**
 * Encuentra el primer <input> (no combobox salvo que se pida) asociado a un <label>
 * que contenga alguna de las palabras clave.
 */
function findInputByLabel(
  keywords: string[],
  options: { combobox?: boolean } = {},
): HTMLInputElement | null {
  const labels = Array.from(document.querySelectorAll<HTMLLabelElement>("label"));
  for (const label of labels) {
    const labelText = norm(label.textContent || "");
    if (!labelText) continue;
    if (!keywords.some((kw) => labelText.includes(norm(kw)))) continue;

    // Subir máximo 2 niveles desde <label> para encontrar el input hermano/hijo
    let container: HTMLElement | null = label.parentElement;
    for (let depth = 0; depth < 3 && container; depth++) {
      const inputs = Array.from(container.querySelectorAll<HTMLInputElement>("input"));
      const match = inputs.find((inp) => {
        if (inp.disabled || inp.readOnly) return false;
        const isCombo = inp.getAttribute("role") === "combobox";
        if (options.combobox) return isCombo;
        return !isCombo && isVisible(inp);
      });
      if (match) return match;
      container = container.parentElement;
    }
  }
  return null;
}

async function selectReactSelectOption(
  comboboxInput: HTMLInputElement,
  candidates: string[],
): Promise<boolean> {
  if (comboboxInput.disabled) return false;

  // Buscar el contenedor del react-select para abrirlo y comprobar si ya tiene valor
  const rsContainer = comboboxInput.closest("[class*='-container']") as HTMLElement | null;
  const control = rsContainer?.querySelector<HTMLElement>("[class*='-control']");
  if (rsContainer?.querySelector("[class*='-singleValue']")) {
    // Ya tiene un valor seleccionado -> no sobrescribir
    return false;
  }

  // Abrir el menú de react-select
  if (control) {
    control.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
  }
  comboboxInput.focus();
  comboboxInput.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));

  await new Promise((r) => setTimeout(r, 150));

  const findOptions = (): HTMLElement[] => {
    const inContainer = rsContainer
      ? Array.from(
          rsContainer.querySelectorAll<HTMLElement>("[role='option'], [id*='-option-']"),
        )
      : [];
    if (inContainer.length > 0) return inContainer;
    return Array.from(
      document.querySelectorAll<HTMLElement>("[role='listbox'] [role='option'], [id^='react-select-'][id*='-option-']"),
    );
  };

  let opts = findOptions();
  if (opts.length === 0 && candidates[0]) {
    // Intentar filtrar escribiendo en el combobox
    setReactInputValue(comboboxInput, candidates[0], true);
    await new Promise((r) => setTimeout(r, 150));
    opts = findOptions();
  }

  if (opts.length === 0) {
    comboboxInput.blur();
    return false;
  }

  let chosen: HTMLElement | undefined;
  for (const cand of candidates) {
    const c = norm(cand);
    chosen = opts.find((o) => norm(o.textContent || "") === c);
    if (chosen) break;
  }
  if (!chosen) {
    for (const cand of candidates) {
      const c = norm(cand);
      if (c.length < 2) continue;
      chosen = opts.find((o) => norm(o.textContent || "").includes(c));
      if (chosen) break;
    }
  }

  if (chosen) {
    chosen.click();
    await new Promise((r) => setTimeout(r, 80));
    return true;
  }

  comboboxInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  comboboxInput.blur();
  return false;
}

async function runLlevaloYaAutofill(values: LlevaloYaValuesPayload): Promise<LlevaloYaFillResult> {
  let filledCount = 0;
  let alreadyFilledCount = 0;
  const noMatchFields: string[] = [];

  const textRules: Array<{
    key: keyof LlevaloYaValuesPayload;
    labelKeywords: string[];
    fallbackSelectors: string[];
    transform?: (val: string) => string;
  }> = [
    {
      key: "primerNombre",
      labelKeywords: ["primer nombre"],
      fallbackSelectors: ["input[placeholder*='Carlos' i]", "#primer-nombre", "input[name='primerNombre']"],
    },
    {
      key: "primerApellido",
      labelKeywords: ["primer apellido"],
      fallbackSelectors: ["input[placeholder*='Ochoa' i]", "#primer-apellido", "input[name='primerApellido']"],
    },
    {
      key: "numeroDocumento",
      labelKeywords: ["numero de documento", "número de documento"],
      fallbackSelectors: ["input[placeholder*='1234567890']", "#numero-documento", "input[name='numeroDocumento']"],
    },
    {
      key: "fechaExpedicion",
      labelKeywords: ["fecha de expedicion", "fecha de expedición"],
      fallbackSelectors: ["input[type='date']", "#fecha-expedicion", "input[name='fechaExpedicion']"],
      transform: formatDateYYYYMMDD,
    },
    {
      key: "telefono",
      labelKeywords: ["numero de celular", "número de celular", "whatsapp"],
      fallbackSelectors: ["input[type='number'][inputmode='numeric']", "#celular", "input[name='celular']"],
      transform: (v) => v.replace(/\D+/g, ""),
    },
    {
      key: "correo",
      labelKeywords: ["correo electronico", "correo electrónico"],
      fallbackSelectors: ["input[inputmode='email']", "input[type='email']", "#correo", "input[name='correo']"],
    },
  ];

  for (const rule of textRules) {
    const rawVal = (values[rule.key] || "").trim();
    if (!rawVal) continue;

    let el = findInputByLabel(rule.labelKeywords);
    if (!el) {
      for (const sel of rule.fallbackSelectors) {
        const cand = document.querySelector<HTMLInputElement>(sel);
        if (cand && !cand.disabled && !cand.readOnly && isVisible(cand)) {
          el = cand;
          break;
        }
      }
    }
    if (!el) continue;

    if (el.value.trim()) {
      alreadyFilledCount += 1;
      continue;
    }

    const finalVal = rule.transform ? rule.transform(rawVal) : rawVal;
    setReactInputValue(el, finalVal);
    flash(el, "#059669");
    filledCount += 1;
  }

  // Departamento (react-select)
  const deptoRaw = (values.departamentoResidencia || "").trim();
  if (deptoRaw) {
    const deptoCombo =
      findInputByLabel(["departamento"], { combobox: true }) ||
      document.querySelector<HTMLInputElement>("#react-select-3-input");
    if (deptoCombo) {
      const shortDepto = norm(deptoRaw).replace(/\b(d\.?\s*c\.?|dc)\b/g, "").trim();
      const ok = await selectReactSelectOption(deptoCombo, [deptoRaw, shortDepto]);
      if (ok) {
        filledCount += 1;
        const box = deptoCombo.closest("[class*='-control']") as HTMLElement | null;
        if (box) flash(box, "#059669");
      } else {
        noMatchFields.push("departamentoResidencia");
      }
    }
  }

  // Género (react-select)
  const sexoNorm = norm(values.sexo || "");
  if (sexoNorm) {
    const generoCombo =
      findInputByLabel(["genero", "género"], { combobox: true }) ||
      document.querySelector<HTMLInputElement>("#react-select-4-input");
    if (generoCombo) {
      const cands =
        sexoNorm === "m" || sexoNorm === "masculino"
          ? ["masculino", "hombre", "m"]
          : sexoNorm === "f" || sexoNorm === "femenino"
            ? ["femenino", "mujer", "f"]
            : [sexoNorm];
      const ok = await selectReactSelectOption(generoCombo, cands);
      if (ok) {
        filledCount += 1;
        const box = generoCombo.closest("[class*='-control']") as HTMLElement | null;
        if (box) flash(box, "#059669");
      } else {
        noMatchFields.push("sexo");
      }
    }
  }

  return { filledCount, alreadyFilledCount, noMatchFields };
}

declare global {
  interface Window {
    __llevaloYaFill?: (values: LlevaloYaValuesPayload) => Promise<LlevaloYaFillResult>;
  }
}

window.__llevaloYaFill = runLlevaloYaAutofill;
