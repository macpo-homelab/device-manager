// Verständliche Meldungen für Name-Felder statt „Eingabe muss dem Format entsprechen“.
(function () {
  "use strict";

  function hostnameProblem(raw) {
    const value = raw.trim();
    if (!value) return "Bitte einen Namen eingeben, z. B. Kueche-Licht.";
    if (value.includes(".")) {
      return "Bitte nur den Namen ohne Domain eingeben, z. B. „" + value.split(".")[0] + "“ statt „" + value + "“.";
    }
    if (/\s/.test(value)) return "Leerzeichen sind nicht erlaubt – Bindestrich verwenden, z. B. Kueche-Licht.";
    if (/[äöüß]/i.test(value)) return "Umlaute und ß sind nicht erlaubt – bitte ae, oe, ue, ss schreiben.";
    const invalid = value.match(/[^A-Za-z0-9-]/g);
    if (invalid) {
      const chars = Array.from(new Set(invalid)).map((c) => "„" + c + "“").join(", ");
      return "Nicht erlaubte Zeichen: " + chars + ". Erlaubt sind Buchstaben, Ziffern und Bindestrich.";
    }
    if (value.startsWith("-") || value.endsWith("-")) return "Der Name darf nicht mit einem Bindestrich beginnen oder enden.";
    if (value.length > 63) return "Der Name darf höchstens 63 Zeichen lang sein (aktuell " + value.length + ").";
    return "";
  }

  function check(input) {
    input.setCustomValidity(hostnameProblem(input.value));
  }

  // Ereignisse auf Dokumentebene: funktioniert auch für Felder, die htmx nachlädt
  document.addEventListener("input", (event) => {
    const el = event.target;
    if (el instanceof HTMLInputElement && el.hasAttribute("data-hostname")) check(el);
  });
  document.addEventListener("change", (event) => {
    const el = event.target;
    if (el instanceof HTMLInputElement && el.hasAttribute("data-hostname")) {
      el.value = el.value.trim(); // Groß-/Kleinschreibung bleibt erhalten (Name)
      check(el);
    }
  });
  // Firmware: Button sagt, welche Version der gewählte Kanal installiert (Daten aus #fw-info)
  function updateFirmwareButton() {
    const info = document.querySelector("[data-fw-info]");
    const select = document.querySelector("select[data-fw-select]");
    const button = document.querySelector("button[data-fw-button]");
    if (!info || !select || !button || info.dataset.checked !== "yes") return;
    const stage = select.value;
    const version = info.dataset[stage] || "";
    let note = button.parentElement.querySelector("[data-fw-none]");
    if (!note) {
      note = document.createElement("span");
      note.className = "hint";
      note.setAttribute("data-fw-none", "");
      button.after(note);
    }
    // Ohne neuere Version gibt es nichts zu tun: Status als Text statt als gesperrter Button
    button.disabled = !version;
    button.hidden = !version;
    button.textContent = "Aktualisieren auf " + version;
    note.textContent = version ? "" : "Keine neuere Version im Kanal " + stage + ".";
  }
  document.addEventListener("change", (event) => {
    if (event.target instanceof HTMLSelectElement && event.target.hasAttribute("data-fw-select")) updateFirmwareButton();
  });
  document.addEventListener("htmx:load", updateFirmwareButton);

  // Zeitangaben (ISO, UTC) in lokaler Zeit des Browsers anzeigen
  const dateFormat = new Intl.DateTimeFormat(navigator.languages, { dateStyle: "medium", timeStyle: "short" });
  function localTimes(root) {
    root.querySelectorAll("time[data-local]").forEach((el) => {
      const date = new Date(el.getAttribute("datetime"));
      if (!Number.isNaN(date.getTime())) {
        el.textContent = dateFormat.format(date);
        el.title = el.getAttribute("datetime");
      }
    });
  }

  // Assistent: abgewählte Schritte ausgrauen, laufenden/fehlgeschlagenen Schritt hervorheben
  function provisionSteps() {
    const band = document.querySelector("[data-steps]");
    if (!band) return;
    document.querySelectorAll("[data-step-toggle]").forEach((box) => {
      const item = band.querySelector('[data-step="' + box.dataset.stepToggle + '"]');
      if (item) item.classList.toggle("skipped", !box.checked);
    });
    const job = document.querySelector("#msg [data-job]");
    band.querySelectorAll("li").forEach((li) => li.classList.remove("current", "done", "failed"));
    if (!job) return;
    const match = /(\d)\/5/.exec(job.dataset.step || "");
    const current = match ? Number(match[1]) : 0;
    band.querySelectorAll("li").forEach((li) => {
      const n = Number(li.dataset.step);
      if (job.dataset.status === "ok") {
        if (!li.classList.contains("skipped")) li.classList.add("done");
      } else if (n < current && !li.classList.contains("skipped")) {
        li.classList.add("done");
      } else if (n === current) {
        li.classList.add(job.dataset.status === "error" ? "failed" : "current");
      }
    });
  }
  document.addEventListener("change", (event) => {
    if (event.target instanceof HTMLInputElement && event.target.hasAttribute("data-step-toggle")) provisionSteps();
  });

  document.addEventListener("htmx:load", (event) => {
    localTimes(event.detail.elt);
    provisionSteps();
  });
  document.addEventListener("DOMContentLoaded", () => {
    localTimes(document);
    provisionSteps();
  });

  // Übernahme fertig (HX-Trigger vom Job): Gerät aus der Liste der gefundenen Geräte entfernen.
  // Die Geräteliste lädt sich über hx-trigger="device-adopted from:body" selbst neu.
  document.body.addEventListener("device-adopted", (event) => {
    const ip = event.detail && event.detail.ip;
    const found = document.querySelector("#found");
    if (!ip || !found) return;
    found.querySelectorAll("tr[data-candidate]").forEach((row) => {
      if (row.dataset.candidate === ip) row.remove();
    });
    const count = found.querySelector("[data-found-count]");
    const left = found.querySelectorAll("tr[data-candidate]").length;
    if (count) count.textContent = String(left);
    const body = found.querySelector("tbody");
    if (body && left === 0) {
      body.innerHTML = '<tr><td colspan="7" class="empty">Alle gefundenen Geräte sind übernommen.</td></tr>';
    }
  });

  // Job für ein Gerät erfolgreich (HX-Trigger): Kopf und Inhalt der Gerätedetails neu laden,
  // damit z. B. Firmware-Version und Zertifikat aktuell sind. Die Job-Meldung in #msg bleibt stehen.
  document.body.addEventListener("device-changed", async (event) => {
    const key = event.detail && event.detail.key;
    const layout = document.querySelector("[data-device-key]");
    if (!key || !layout || layout.dataset.deviceKey !== key) return;
    let html;
    try {
      const response = await fetch(window.location.href, { headers: { Accept: "text/html" } });
      if (!response.ok) return;
      html = await response.text();
    } catch {
      return;
    }
    const fresh = new DOMParser().parseFromString(html, "text/html");
    document.querySelectorAll("[data-refresh][id]").forEach((old) => {
      const next = fresh.getElementById(old.id);
      if (!next) return;
      old.replaceWith(next);
      htmx.process(next);
      localTimes(next);
    });
  });

  // Auswahlliste filtern (z. B. „Gerät austauschen“): alle Suchbegriffe müssen in Text oder Gruppe
  // (Hersteller) vorkommen. Der erste Treffer wird ausgewählt, wenn die bisherige Auswahl herausfällt.
  function filterSelect(input) {
    const select = document.getElementById(input.dataset.filterSelect);
    if (!select) return;
    const terms = input.value.toLocaleLowerCase().split(/\s+/).filter(Boolean);
    let first = null;
    let hits = 0;
    select.querySelectorAll("option").forEach((option) => {
      if (!option.value) return;
      const group = option.parentElement instanceof HTMLOptGroupElement ? option.parentElement.label : "";
      const text = `${option.textContent} ${group}`.toLocaleLowerCase();
      const match = terms.every((term) => text.includes(term));
      option.hidden = !match;
      if (match) {
        hits += 1;
        first = first || option;
      }
    });
    select.querySelectorAll("optgroup").forEach((group) => {
      group.hidden = !group.querySelector("option:not([hidden])");
    });
    const current = select.selectedOptions[0];
    if (terms.length && first && (!current || !current.value || current.hidden)) select.value = first.value;
    const count = document.querySelector(`[data-filter-count="${input.dataset.filterSelect}"]`);
    if (count) count.textContent = terms.length ? (hits ? `${hits} Treffer` : "Kein Gerät gefunden") : "";
  }
  document.addEventListener("input", (event) => {
    if (event.target instanceof HTMLInputElement && event.target.dataset.filterSelect) filterSelect(event.target);
  });
  document.addEventListener("keydown", (event) => {
    // Enter im Suchfeld schickt das Formular nicht ab, sondern bestätigt nur den Treffer
    if (event.key === "Enter" && event.target instanceof HTMLInputElement && event.target.dataset.filterSelect) {
      event.preventDefault();
      document.getElementById(event.target.dataset.filterSelect)?.focus();
    }
  });

  // Gerät austauschen: Zuordnung und Einstufung „wichtig“ sofort im Browser prüfen, ohne die Vorschau neu zu laden.
  // Wichtige Entitäten ohne Partner sperren den Start (abwählbar, dann wie Diagnose-Entitäten), bewusst entfallende
  // werden gezählt, eine doppelt gewählte neue Entität sperrt den Start. Der Server plant beim Start neu und prüft.
  function checkMapping(form) {
    const section = form.closest(".replace-preview");
    if (!section) return;
    const rows = Array.from(form.querySelectorAll("tbody tr"));
    const selects = Array.from(form.querySelectorAll("select"));
    const counts = new Map();
    selects.forEach((s) => s.value && counts.set(s.value, (counts.get(s.value) || 0) + 1));
    let missing = 0;
    let dropped = 0;
    let duplicate = false;
    rows.forEach((row) => {
      const box = row.querySelector("input[data-important]");
      const required = Boolean(box && box.checked);
      row.toggleAttribute("data-required", required);
      row.classList.toggle("important", required);
      const select = row.querySelector("select");
      const twice = Boolean(select && select.value && select.value !== "?") && counts.get(select.value) > 1;
      if (select) select.setAttribute("aria-invalid", String(twice));
      const lacking = required && (!select || select.value === "?"); // kein (freier) Partner
      if (lacking) missing += 1;
      if (required && select && select.value === "") dropped += 1;
      duplicate = duplicate || twice;
      row.classList.toggle("missing", lacking || twice);
    });
    const note = (name, count) => {
      const el = section.querySelector(`[data-mapping-${name}]`);
      if (!el) return;
      el.hidden = !count;
      const number = el.querySelector("[data-count]");
      if (number) number.textContent = String(count);
    };
    note("missing", missing);
    note("dropped", dropped);
    note("duplicate", duplicate ? 1 : 0);
    const button = section.querySelector("[data-run-button]");
    if (button) {
      const blocked = missing > 0 || duplicate;
      button.hidden = blocked;
      button.disabled = blocked;
      section.querySelector("[data-run-hint]").hidden = blocked;
      section.querySelector("[data-run-blocked]").hidden = !blocked;
    }
  }
  document.addEventListener("change", (event) => {
    const el = event.target;
    const form = el instanceof HTMLSelectElement || el instanceof HTMLInputElement ? el.closest("form[data-mapping]") : null;
    if (form) checkMapping(form);
  });
  document.addEventListener("htmx:load", (event) => {
    event.detail.elt.querySelectorAll("form[data-mapping]").forEach(checkMapping);
  });

  // Passwort: Auge blendet ein/aus (Abruf per htmx nur beim Einblenden), Kopieren holt es per POST
  document.addEventListener(
    "click",
    (event) => {
      const eye = event.target instanceof Element ? event.target.closest("[data-toggle-password]") : null;
      if (!eye) return;
      const shown = document.querySelector(eye.getAttribute("hx-target"));
      if (shown && shown.childElementCount > 0) {
        // Schon sichtbar: ausblenden, htmx-Anfrage unterdrücken (Capture-Phase vor dem htmx-Listener)
        event.stopPropagation();
        event.preventDefault();
        shown.replaceChildren();
        eye.setAttribute("aria-pressed", "false");
        eye.setAttribute("aria-label", "Passwort anzeigen");
        eye.title = "Passwort anzeigen";
      } else {
        eye.setAttribute("aria-pressed", "true");
        eye.setAttribute("aria-label", "Passwort ausblenden");
        eye.title = "Passwort ausblenden";
      }
    },
    true,
  );

  async function fetchPassword(url) {
    // POST mit HX-Request wie htmx (Request-Guard); Antwort nicht cachebar
    const response = await fetch(url, { method: "POST", headers: { "HX-Request": "true" }, cache: "no-store" });
    if (!response.ok) throw new Error("HTTP " + response.status);
    const doc = new DOMParser().parseFromString(await response.text(), "text/html");
    const code = doc.querySelector("code.secret");
    if (!code) throw new Error((doc.body.textContent || "").trim() || "kein Passwort");
    return code.textContent.trim();
  }

  function flash(button, text, ok) {
    const label = button.getAttribute("aria-label");
    button.classList.add(ok ? "done" : "failed");
    button.setAttribute("aria-label", text);
    button.title = text;
    setTimeout(() => {
      button.classList.remove("done", "failed");
      button.setAttribute("aria-label", label);
      button.title = label === "Passwort kopieren" ? "Passwort in die Zwischenablage kopieren" : label;
    }, 1500);
  }

  document.addEventListener("click", async (event) => {
    const button = event.target instanceof Element ? event.target.closest("[data-copy-password]") : null;
    if (!button) return;
    try {
      const password = await fetchPassword(button.getAttribute("data-copy-password"));
      await navigator.clipboard.writeText(password);
      flash(button, "Kopiert", true);
    } catch (err) {
      flash(button, "Kopieren fehlgeschlagen: " + err.message, false);
    }
  });

  // Kleine Bedienhelfer: Kopieren, Liste schließen, Ansicht neu laden
  document.addEventListener("click", (event) => {
    const el = event.target instanceof Element ? event.target.closest("[data-copy],[data-dismiss],[data-reload]") : null;
    if (!el) return;
    if (el.hasAttribute("data-reload")) location.reload();
    if (el.hasAttribute("data-dismiss")) {
      const target = document.querySelector(el.getAttribute("data-dismiss"));
      if (target) target.replaceChildren();
    }
    if (el.hasAttribute("data-copy")) {
      const source = document.querySelector(el.getAttribute("data-copy"));
      if (source && navigator.clipboard) {
        navigator.clipboard.writeText(source.textContent.trim()).then(() => {
          el.textContent = "Kopiert";
        });
      }
    }
  });

  document.addEventListener(
    "invalid",
    (event) => {
      const el = event.target;
      if (el instanceof HTMLInputElement && el.hasAttribute("data-hostname")) check(el);
    },
    true,
  );
})();
