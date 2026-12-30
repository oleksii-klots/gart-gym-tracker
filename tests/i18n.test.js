/* Dictionary parity, pluralization and static-shell checks for static/i18n.js.
 *
 * Run: node --test tests/i18n.test.js
 */
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const assert = require("node:assert/strict");

const ROOT = path.join(__dirname, "..");
const I18n = require(path.join(ROOT, "static", "i18n.js"));
const INDEX_HTML = fs.readFileSync(path.join(ROOT, "static", "index.html"), "utf8");
const SW_JS = fs.readFileSync(path.join(ROOT, "static", "sw.js"), "utf8");

const { DICTS, SUPPORTED } = I18n;

test("supported languages are en and uk and both dictionaries exist", () => {
  assert.deepEqual(SUPPORTED, ["en", "uk"]);
  assert.deepEqual(Object.keys(DICTS).sort(), ["en", "uk"]);
});

test("dictionaries have full key parity between en and uk", () => {
  const enKeys = Object.keys(DICTS.en).sort();
  const ukKeys = Object.keys(DICTS.uk).sort();
  assert.deepEqual(enKeys, ukKeys);
  assert.ok(enKeys.length > 50, "dictionary unexpectedly small: " + enKeys.length);
});

test("every dictionary value is a non-empty string in both languages", () => {
  for (const lang of SUPPORTED) {
    for (const [key, value] of Object.entries(DICTS[lang])) {
      assert.equal(typeof value, "string", lang + ":" + key);
      assert.ok(value.trim().length > 0, "empty value: " + lang + ":" + key);
    }
  }
});

function leadingTokens(value) {
  const match = /^(\S+)\s+(\S[\s\S]*)$/.exec(value);
  assert.ok(match, "label has no leading glyph token plus text: " + JSON.stringify(value));
  return { token: match[1], rest: match[2] };
}

function isGlyphToken(token) {
  const hasGlyph = /[\u2190-\u21FF\u2300-\u27BF\u2B00-\u2BFF\uFE0F\u{1F000}-\u{1FAFF}]/u.test(token);
  const hasAlnum = /[\p{L}\p{N}]/u.test(token);
  return hasGlyph && !hasAlnum;
}

test("every action-button label keeps one leading emoji glyph in both languages", () => {
  const buttonKeys = Object.keys(DICTS.en).filter((key) => key.startsWith("btn."));
  assert.ok(buttonKeys.length >= 20, "expected the shell action buttons in btn.*");
  for (const key of buttonKeys) {
    const en = leadingTokens(DICTS.en[key]);
    const uk = leadingTokens(DICTS.uk[key]);
    assert.ok(isGlyphToken(en.token), "not a leading glyph in en: " + key + " " + JSON.stringify(DICTS.en[key]));
    assert.ok(isGlyphToken(uk.token), "not a leading glyph in uk: " + key + " " + JSON.stringify(DICTS.uk[key]));
    assert.equal(en.token, uk.token, "glyph differs between languages for " + key);
    assert.match(en.rest, /^\p{L}/u, "en label after glyph must start with a letter: " + key);
    assert.match(uk.rest, /^\p{L}/u, "uk label after glyph must start with a letter: " + key);
    assert.equal(/\p{Extended_Pictographic}/u.test(en.rest), false, "extra glyph inside en label: " + key);
    assert.equal(/\p{Extended_Pictographic}/u.test(uk.rest), false, "extra glyph inside uk label: " + key);
  }
});

test("backup action labels keep the design-table wording in both languages", () => {
  assert.equal(DICTS.en["btn.backupExport"], "💾 Export backup");
  assert.equal(DICTS.uk["btn.backupExport"], "💾 Експортувати резервну копію");
  assert.equal(DICTS.en["btn.backupImport"], "📥 Import backup");
  assert.equal(DICTS.uk["btn.backupImport"], "📥 Імпортувати резервну копію");
  assert.equal(DICTS.en["btn.backupConfirm"], "✅ Restore backup");
  assert.equal(DICTS.uk["btn.backupConfirm"], "✅ Відновити копію");
  assert.equal(DICTS.en["btn.backupCancel"], "↩️ Cancel");
  assert.equal(DICTS.uk["btn.backupCancel"], "↩️ Скасувати");
  assert.equal(DICTS.en["backup.currentLabel"], "Current data");
  assert.equal(DICTS.uk["backup.currentLabel"], "Поточні дані");
  assert.equal(DICTS.en["backup.incomingLabel"], "Backup file");
  assert.equal(DICTS.uk["backup.incomingLabel"], "Файл копії");
  assert.equal(DICTS.en["backup.sessions"], "Workouts");
  assert.equal(DICTS.uk["backup.sessions"], "Тренування");
});

test("local-runtime shell copy (splash, install tip, BYOK) exists in both languages", () => {
  for (const key of [
    "splash.loading",
    "splash.ready",
    "splash.failed",
    "install.tip",
    "install.tipIos",
    "btn.installDismiss",
    "ai.title",
    "ai.hint",
    "btn.aiConfigure",
    "ai.provider",
    "ai.baseUrl",
    "ai.model",
    "ai.apiKey",
    "ai.corsNote",
    "btn.aiSave",
    "btn.aiClear",
    "ai.saved",
    "ai.cleared",
    "ai.incomplete",
    "ai.notEnabled",
    "ai.storageFailed",
    "ai.syncFailed",
  ]) {
    assert.ok(Object.prototype.hasOwnProperty.call(DICTS.en, key), "missing en key: " + key);
    assert.ok(Object.prototype.hasOwnProperty.call(DICTS.uk, key), "missing uk key: " + key);
    assert.notEqual(DICTS.en[key], DICTS.uk[key], "untranslated copy: " + key);
  }
  // The iOS install copy must name Share → Add to Home Screen and protect history.
  assert.match(DICTS.en["install.tipIos"], /Share/);
  assert.match(DICTS.en["install.tipIos"], /Add to Home Screen/);
  assert.match(DICTS.en["install.tipIos"], /workout history/);
  assert.match(DICTS.uk["install.tipIos"], /Поділитися/);
  assert.match(DICTS.uk["install.tipIos"], /Домівка/);
  assert.match(DICTS.uk["install.tipIos"], /історію тренувань/);
  // New action labels keep the single-leading-glyph rule (the btn.* loop
  // above runs over every key, these pin the exact expected wording).
  assert.equal(DICTS.en["btn.aiSave"], "💾 Save");
  assert.equal(DICTS.uk["btn.aiSave"], "💾 Зберегти");
  assert.equal(DICTS.en["btn.aiClear"], "🗑 Clear");
  assert.equal(DICTS.uk["btn.aiClear"], "🗑 Очистити");
  assert.equal(DICTS.en["btn.aiConfigure"], "⚙️ Configure AI coach");
  assert.equal(DICTS.uk["btn.aiConfigure"], "⚙️ Налаштувати AI-тренера");
  assert.equal(DICTS.en["btn.installDismiss"], "✕ Dismiss");
  assert.equal(DICTS.uk["btn.installDismiss"], "✕ Закрити");
});

test("English pluralization selects one for 1 and other otherwise", () => {
  const forms = { one: "{count} exercise", other: "{count} exercises" };
  assert.equal(I18n.plural("en", 1, forms), "1 exercise");
  assert.equal(I18n.plural("en", 2, forms), "2 exercises");
  assert.equal(I18n.plural("en", 0, forms), "0 exercises");
  assert.equal(I18n.plural("en", 11, forms), "11 exercises");
});

test("Ukrainian pluralization selects one/few/many for 1/2/5/11/21", () => {
  const forms = { one: "{count} вправа", few: "{count} вправи", many: "{count} вправ" };
  assert.equal(I18n.plural("uk", 1, forms), "1 вправа");
  assert.equal(I18n.plural("uk", 2, forms), "2 вправи");
  assert.equal(I18n.plural("uk", 5, forms), "5 вправ");
  assert.equal(I18n.plural("uk", 11, forms), "11 вправ");
  assert.equal(I18n.plural("uk", 21, forms), "21 вправа");
  assert.equal(I18n.plural("uk", 22, forms), "22 вправи");
  assert.equal(I18n.plural("uk", 12, forms), "12 вправ");
  assert.equal(I18n.plural("uk", 0, forms), "0 вправ");
});

test("pluralization rejects a missing form and an unsupported language", () => {
  assert.throws(() => I18n.plural("en", 1, { other: "x" }), /missing plural form/);
  assert.throws(() => I18n.plural("uk", 2, { one: "a", many: "c" }), /missing plural form/);
  assert.throws(() => I18n.plural("de", 1, { one: "a", other: "b" }), /unsupported language/);
});

test("t interpolates {var} placeholders and fails visibly on missing key or var", () => {
  assert.equal(I18n.t("en", "btn.timerRecord", { minutes: 5 }), "⏳ Record (5 min)");
  assert.equal(I18n.t("uk", "btn.timerRecord", { minutes: 5 }), "⏳ Записати (5 хв)");
  assert.equal(I18n.t("en", "app.title"), "GART");
  assert.equal(I18n.t("en", "app.fullTitle"), "GART: Gym Tracker & Coach");
  assert.equal(I18n.t("uk", "app.fullTitle"), "GART: Трекер і тренер");
  assert.throws(() => I18n.t("en", "no.such.key"), /missing key/);
  assert.throws(() => I18n.t("uk", "no.such.key"), /missing key/);
  assert.throws(() => I18n.t("en", "btn.timerRecord"), /missing variable/);
  assert.throws(() => I18n.t("en", "btn.timerRecord", {}), /missing variable/);
  assert.throws(() => I18n.t("de", "app.title"), /unsupported language/);
  assert.throws(() => I18n.t(null, "app.title"), /unsupported language/);
});

test("every data-i18n key in the static shell exists in both dictionaries", () => {
  const keys = new Set();
  const re = /data-i18n(?:-placeholder|-aria|-title|-content)?="([^"]+)"/g;
  let match = re.exec(INDEX_HTML);
  while (match) {
    keys.add(match[1]);
    match = re.exec(INDEX_HTML);
  }
  assert.ok(keys.size >= 50, "static shell has no data-i18n bindings: " + keys.size);
  for (const key of keys) {
    assert.ok(Object.prototype.hasOwnProperty.call(DICTS.en, key), "missing en key for shell: " + key);
    assert.ok(Object.prototype.hasOwnProperty.call(DICTS.uk, key), "missing uk key for shell: " + key);
  }
});

function fakeElement(attrs) {
  const attributes = Object.assign({}, attrs);
  return {
    attributes,
    textContent: "",
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(attributes, name) ? attributes[name] : null;
    },
    setAttribute(name, value) {
      attributes[name] = String(value);
    },
  };
}

test("applyStaticTranslations updates html lang, title and every data-i18n* binding", () => {
  const textEl = fakeElement({ "data-i18n": "workout.generateTitle" });
  const placeholderEl = fakeElement({ "data-i18n-placeholder": "steering.placeholder" });
  const ariaEl = fakeElement({ "data-i18n-aria": "app.language" });
  const titleEl = fakeElement({ "data-i18n-title": "picker.title" });
  const contentEl = fakeElement({ "data-i18n-content": "app.description" });
  const groups = {
    "[data-i18n]": [textEl],
    "[data-i18n-placeholder]": [placeholderEl],
    "[data-i18n-aria]": [ariaEl],
    "[data-i18n-title]": [titleEl],
    "[data-i18n-content]": [contentEl],
  };
  const html = { attributes: {}, setAttribute(name, value) { this.attributes[name] = String(value); } };
  const doc = {
    documentElement: html,
    title: "Щоденник тренувань",
    querySelectorAll(selector) { return groups[selector] || []; },
  };

  I18n.applyStaticTranslations("en", doc);
  assert.equal(html.attributes.lang, "en");
  assert.equal(doc.title, "GART: Gym Tracker & Coach");
  assert.equal(textEl.textContent, "Generate a workout");
  assert.equal(placeholderEl.getAttribute("placeholder"), DC("steering.placeholder", "en"));
  assert.equal(ariaEl.getAttribute("aria-label"), "Language");
  assert.equal(titleEl.getAttribute("title"), "Pick an exercise");
  assert.equal(contentEl.getAttribute("content"), DICTS.en["app.description"]);

  I18n.applyStaticTranslations("uk", doc);
  assert.equal(html.attributes.lang, "uk");
  assert.equal(doc.title, "GART: Трекер і тренер");
  assert.equal(textEl.textContent, "Згенерувати тренування");
  assert.equal(placeholderEl.getAttribute("placeholder"), DICTS.uk["steering.placeholder"]);
  assert.equal(ariaEl.getAttribute("aria-label"), "Мова");
  assert.equal(titleEl.getAttribute("title"), "Обрати вправу");

  assert.throws(() => I18n.applyStaticTranslations("de", doc), /unsupported language/);
  assert.throws(() => I18n.applyStaticTranslations("en", null), /requires a document/);
});

function DC(key, lang) {
  return DICTS[lang][key];
}

test("label accessors localize enum slugs and fall back to the raw value", () => {
  assert.equal(I18n.typeLabel("en", "compound"), "Compound");
  assert.equal(I18n.typeLabel("uk", "compound"), "Базова");
  assert.equal(I18n.equipmentLabel("en", "barbell"), "Barbell");
  assert.equal(I18n.equipmentLabel("uk", "barbell"), "Штанга");
  assert.equal(I18n.levelLabel("en", "intermediate"), "Intermediate");
  assert.equal(I18n.levelLabel("uk", "intermediate"), "Середній");
  assert.equal(I18n.zoneLabel("en", "lower_back"), "Lower back");
  assert.equal(I18n.zoneLabel("uk", "lower_back"), "Поперек");
  assert.equal(I18n.feelLabel("en", 3), "Hard");
  assert.equal(I18n.feelLabel("uk", 3), "Важко");
  assert.equal(I18n.feelLabel("en", null), "");
  assert.equal(I18n.muscleLabel("en", "lower back"), "Lower back");
  assert.equal(I18n.muscleLabel("uk", "lower back"), "Поперек");
  assert.equal(I18n.muscleLabel("en", "custom_slug"), "custom_slug");
  assert.equal(I18n.typeLabel("uk", "weird"), "weird");
});

test("groupName and templateDisplayName localize shipped names and keep custom ones verbatim", () => {
  assert.equal(I18n.groupName("en", { id: "chest", name: "Груди", name_en: "Chest" }), "Chest");
  assert.equal(I18n.groupName("uk", { id: "chest", name: "Груди", name_en: "Chest" }), "Груди");
  assert.equal(I18n.groupName("en", "hamstrings_glutes"), "Hamstrings / Glutes");
  assert.equal(I18n.groupName("uk", "hamstrings_glutes"), "Сідниці / задня поверхня стегна");
  assert.equal(I18n.groupName("en", "unknown_group"), "unknown_group");

  const starterUk = "🏋️ День 1 · Спина / Груди / Руки";
  const starterEn = "🏋️ Day 1 · Back / Chest / Arms";
  assert.equal(I18n.templateDisplayName("en", starterUk), starterEn);
  assert.equal(I18n.templateDisplayName("uk", starterEn), starterUk);
  assert.equal(I18n.templateDisplayName("en", "Свій день"), "Custom day");
  assert.equal(I18n.templateDisplayName("uk", "Custom day"), "Свій день");
  assert.equal(I18n.templateDisplayName("en", "My custom split"), "My custom split");
  assert.equal(I18n.templateDisplayName("uk", "My custom split"), "My custom split");
});

test("exercise helpers render English primary in en and Ukrainian primary with subtitle in uk", () => {
  const exercise = {
    name: "Жим лежачи",
    name_en: "Bench press",
    notes: "Тримайте лопатки зведеними",
    notes_en: "Keep shoulder blades pinned",
    instructions: ["Крок один", "Крок два"],
    instructions_en: ["Step one", "Step two"],
  };
  assert.equal(I18n.exerciseTitle("en", exercise), "Bench press");
  assert.equal(I18n.exerciseTitle("uk", exercise), "Жим лежачи");
  assert.equal(I18n.exerciseSubtitle("en", exercise), "");
  assert.equal(I18n.exerciseSubtitle("uk", exercise), "Bench press");
  assert.equal(I18n.exerciseNotes("en", exercise), "Keep shoulder blades pinned");
  assert.equal(I18n.exerciseNotes("uk", exercise), "Тримайте лопатки зведеними");
  assert.deepEqual(I18n.exerciseSteps("en", exercise), ["Step one", "Step two"]);
  assert.deepEqual(I18n.exerciseSteps("uk", exercise), ["Крок один", "Крок два"]);

  const custom = { name: "Моя вправа", notes: "нотатка", instructions: ["Крок"] };
  assert.equal(I18n.exerciseTitle("en", custom), "Моя вправа");
  assert.equal(I18n.exerciseSubtitle("uk", custom), "");
  assert.equal(I18n.exerciseNotes("en", custom), "нотатка");
  assert.deepEqual(I18n.exerciseSteps("en", custom), ["Крок"]);
  assert.deepEqual(I18n.exerciseSteps("uk", custom), ["Крок"]);
  assert.equal(I18n.exerciseTitle("en", null), "");
  assert.deepEqual(I18n.exerciseSteps("uk", null), []);
});

test("shell loads i18n before app.js and sw caches it under v49, not the previous name", () => {
  assert.ok(INDEX_HTML.indexOf("/static/i18n.js") !== -1);
  assert.ok(INDEX_HTML.indexOf("/static/i18n.js") < INDEX_HTML.indexOf("/static/app.js"));
  assert.ok(SW_JS.includes('"/static/i18n.js"'));
  assert.ok(SW_JS.includes('const CACHE_NAME = "gym-tracker-v78";'));
  const previous = "gym-tracker-v4" + "8";
  for (const name of ["app.js", "i18n.js", "sw.js", "index.html", "styles.css"]) {
    const source = fs.readFileSync(path.join(ROOT, "static", name), "utf8");
    assert.equal(source.includes(previous), false, "stale cache name in static/" + name);
  }
});
