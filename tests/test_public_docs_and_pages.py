"""Public Welcome & Docs site contract (public-docs-and-cloudflare-deploy §0–§1, #92).

Pins the zero-build bilingual `site/` source: local-only assets and design
tokens, complete `en`/`uk` dictionaries with key parity, every visible string
bound to a dictionary key with an English fallback that matches the dictionary,
required install/guide/Docker/attribution content, `{{GYM_VERSION}}` injection
tokens (badge + Docker snippet + footer) with no hardcoded release tag, the
`./app/?lang=<en|uk>` handoff without loading `/app/` runtime assets, and the
language resolution / persistence helpers in `site/site.js`. The exercise
site ships twelve AI-generated watercolor illustration pairs (six gallery
exercises plus six joint-safety demo exercises) with bilingual illustration
copy and an AI-generated-example disclaimer footnote.

Also pins the combined Cloudflare Workers Static Assets bundle built by
`scripts/build_static.py` (`/` docs + `/app/` offline app + `_headers`, baked version,
public `--site-url` canonical/`og:url`, Workers Static Assets limits, zero broken
relative links), the root `wrangler.json` for Worker `gart`, the tag-only
`release.yml` deploy-site contract (`v*` tags, `production` environment, fail-fast
secret/variable check, `scripts/patch_wrangler.py`, wrangler action pinned to
`wranglerVersion: "4.175.0"` with `command: deploy`), the on-demand
`deploy-site.yml` workflow, and the maintainer runbook.
"""

from __future__ import annotations

import json
import re
import subprocess
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path

import pytest

from scripts import build_static

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = PROJECT_ROOT / "site"
INDEX_HTML_PATH = SITE_DIR / "index.html"
STYLES_CSS_PATH = SITE_DIR / "styles.css"
SITE_JS_PATH = SITE_DIR / "site.js"
FAVICON_PATH = SITE_DIR / "favicon.png"

CYRILLIC = re.compile(r"[А-Яа-яІіЇїЄєҐґ]")
HARDCODED_VERSION = re.compile(r"\bv\d+\.\d+\.\d+(?:[-+][0-9A-Za-z._-]+)?\b")
URL_PATTERN = re.compile(r"https?://[^\s\"'<>]+")
GLYPH_TOKEN = re.compile(r"[\u2190-\u21FF\u2300-\u27BF\u2B00-\u2BFF\uFE0F\U0001F000-\U0001FAFF]", re.UNICODE)

# Keys whose Ukrainian value is legitimately identical to English (product/tool
# names or non-Cyrillic attribution tokens).
SAME_IN_BOTH = {
    "brand.name",
    "install.iphone.tab",
    "install.android.tab",
    "docker.snippetTitle",
    "footer.github",
}

# Keys rendered dynamically by interactive widgets or copy feedback (not bound
# directly on static HTML elements at initial parse).
DYNAMIC_DICTIONARY_KEYS = {
    "showcase.capSession",
    "showcase.capCatalog",
    "showcase.capHistory",
    "showcase.altWorkout",
    "showcase.altSession",
    "showcase.altCatalog",
    "showcase.altHistory",
    "safety.statusActive",
    "safety.badgeRisk",
    "safety.badgeSafe",
    "gallery.frameStart",
    "gallery.frameEnd",
    "gallery.flip",
    "docker.copied",
    "docker.copiedFeedback",
    "docker.copyFailed",
    "menu.featuresDesc",
    "menu.safetyDesc",
    "menu.galleryDesc",
    "menu.installDesc",
}

EXPECTED_GALLERY_IDS = (
    "Barbell_Deadlift",
    "Arnold_Dumbbell_Press",
    "Chin-Up",
    "Barbell_Bench_Press_-_Medium_Grip",
    "Barbell_Lunge",
    "Decline_Crunch",
)

EXPECTED_SAFETY_ILLUSTRATION_IDS = (
    "Barbell_Guillotine_Bench_Press",
    "Cable_Chest_Press",
    "Narrow_Stance_Leg_Press",
    "Close-Grip_Front_Lat_Pulldown",
    "Barbell_Curl",
    "Cable_Hammer_Curls_-_Rope_Attachment",
)

EXPECTED_ILLUSTRATION_IDS = EXPECTED_GALLERY_IDS + EXPECTED_SAFETY_ILLUSTRATION_IDS

EXPECTED_GALLERY_EXERCISES = (
    {
        "id": "Barbell_Deadlift",
        "en": "Barbell Deadlift",
        "uk": "Станова тяга",
        "badgesEn": ["Back", "Barbell", "Intermediate"],
        "badgesUk": ["Спина", "Штанга", "Середній"],
    },
    {
        "id": "Arnold_Dumbbell_Press",
        "en": "Arnold Dumbbell Press",
        "uk": "Жим Арнольда",
        "badgesEn": ["Shoulders", "Dumbbell", "Intermediate"],
        "badgesUk": ["Плечі", "Гантелі", "Середній"],
    },
    {
        "id": "Chin-Up",
        "en": "Chin-Up",
        "uk": "Підтягування зворотним хватом",
        "badgesEn": ["Back", "Bodyweight", "Beginner"],
        "badgesUk": ["Спина", "Власна вага", "Початківець"],
    },
    {
        "id": "Barbell_Bench_Press_-_Medium_Grip",
        "en": "Barbell Bench Press - Medium Grip",
        "uk": "Жим штанги лежачи середнім хватом",
        "badgesEn": ["Chest", "Barbell", "Beginner"],
        "badgesUk": ["Груди", "Штанга", "Початківець"],
    },
    {
        "id": "Barbell_Lunge",
        "en": "Barbell Lunge",
        "uk": "Випад зі штангою",
        "badgesEn": ["Quads", "Barbell", "Intermediate"],
        "badgesUk": ["Квадрицепс", "Штанга", "Середній"],
    },
    {
        "id": "Decline_Crunch",
        "en": "Decline Crunch",
        "uk": "Скручування на похилій лаві",
        "badgesEn": ["Abs", "Bodyweight", "Intermediate"],
        "badgesUk": ["Прес", "Власна вага", "Середній"],
    },
)

EXPECTED_DOCKER_SNIPPET = (
    "services:\n"
    "  gym-tracker:\n"
    "    image: ghcr.io/oleksii-klots/gart-gym-tracker:{{GYM_VERSION}}\n"
    "    container_name: gym-tracker\n"
    "    restart: unless-stopped\n"
    "    ports:\n"
    '      - "8099:8099"\n'
    "    volumes:\n"
    "      - ./data:/data\n"
    "    environment:\n"
    "      GYM_DB_PATH: /data/gym.db"
)

ALLOWED_EXTERNAL_URL_PREFIXES = (
    "https://github.com/oleksii-klots/gart-gym-tracker",
    "https://github.com/yuhonas/free-exercise-db",
    "http://localhost:8099",
)

NODE_PROBE = r"""
const path = require("path");
const Site = require(path.join(process.argv[1], "site", "site.js"));

function memoryStorage() {
  const map = new Map();
  return {
    getItem(key) { return map.has(key) ? map.get(key) : null; },
    setItem(key, value) { map.set(key, String(value)); },
    dump() { return Object.fromEntries(map.entries()); },
  };
}

(async () => {
  const storage = memoryStorage();
  const storedAfter = Site.storeLanguage(storage, "uk");
  const storedValues = storage.dump();
  const throwingStorage = {
    getItem() { throw new Error("denied"); },
    setItem() { throw new Error("denied"); },
  };
  const clipboard = [];
  const copyOk = await Site.copyText("snippet text", {
    navigator: { clipboard: { writeText(text) { clipboard.push(text); return Promise.resolve(); } } },
    document: null,
  });
  let copyReject = null;
  try {
    await Site.copyText("snippet text", {
      navigator: { clipboard: { writeText() { return Promise.reject(new Error("denied")); } } },
      document: null,
    });
  } catch (err) {
    copyReject = err.message;
  }
  let legacyReject = null;
  try {
    await Site.copyText("snippet text", { navigator: {}, document: null });
  } catch (err) {
    legacyReject = err.message;
  }
  const out = {
    supported: Site.SUPPORTED,
    defaultLanguage: Site.DEFAULT_LANGUAGE,
    storageKey: Site.STORAGE_KEY,
    dictionaries: Site.DICTIONARIES,
    gallery: Site.GALLERY_EXERCISES,
    resolve: {
      storedUk: Site.resolveLanguage({ stored: "uk", languages: ["en-US"], language: "en-US" }),
      storedEn: Site.resolveLanguage({ stored: "en", languages: ["uk-UA"], language: "uk-UA" }),
      invalidStoredFallsThrough: Site.resolveLanguage({ stored: "de", languages: ["uk-UA"], language: "uk-UA" }),
      ukLocale: Site.resolveLanguage({ languages: ["uk-UA", "en-US"], language: "uk-UA" }),
      plainUk: Site.resolveLanguage({ languages: ["uk"], language: "uk" }),
      ukFromLanguageOnly: Site.resolveLanguage({ languages: [], language: "uk-UA" }),
      enLocale: Site.resolveLanguage({ languages: ["en-US"], language: "en-US" }),
      otherLocale: Site.resolveLanguage({ languages: ["de-DE"], language: "de-DE" }),
      empty: Site.resolveLanguage({}),
      stringLanguages: Site.resolveLanguage({ languages: "uk-UA" }),
    },
    hrefs: { en: Site.appHref("en"), uk: Site.appHref("uk") },
    translateUnknown: (() => {
      try { Site.translate("en", "no.such.key"); return null; }
      catch (err) { return err.message; }
    })(),
    translateUk: Site.translate("uk", "hero.openApp"),
    storage: {
      storedAfter,
      storedValues,
      readStored: Site.readStoredLanguage(storage),
      invalidStored: Site.readStoredLanguage({ getItem() { return "de"; } }),
      throwingRead: Site.readStoredLanguage(throwingStorage),
      storeThrowing: Site.storeLanguage(throwingStorage, "uk"),
      storeInvalid: (() => {
        try { Site.storeLanguage(storage, "de"); return null; }
        catch (err) { return err.message; }
      })(),
    },
    copy: { copyOk, clipboard, copyReject, legacyReject },
  };
  process.stdout.write(JSON.stringify(out));
})().catch((err) => {
  console.error(err && err.stack ? err.stack : String(err));
  process.exit(1);
});
"""


@lru_cache(maxsize=1)
def _site_probe() -> dict:
    result = subprocess.run(
        ["node", "-e", NODE_PROBE, str(PROJECT_ROOT)],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


MENU_PROBE = r"""
const path = require("path");
const assert = require("assert");
const Site = require(path.join(process.argv[1], "site", "site.js"));

const elements = [];
const doc = {
  activeElement: null,
  documentElement: null,
  body: null,
  _listeners: {},
  addEventListener(type, fn) {
    (this._listeners[type] = this._listeners[type] || []).push(fn);
  },
  getElementById(id) { return elements.find((el) => el.id === id) || null; },
  querySelector(selector) { return elements.find((el) => matches(el, selector)) || null; },
  querySelectorAll(selector) { return elements.filter((el) => matches(el, selector)); },
  createElement(tag) { return makeEl(tag, {}); },
  createTextNode(text) { return { textContent: String(text) }; },
};

function matches(el, selector) {
  return selector.split(",").some((part) => {
    const sel = part.trim();
    let rest = sel;
    const tagMatch = rest.match(/^([a-zA-Z][\w-]*)/);
    if (tagMatch) {
      if (el.tagName !== tagMatch[1].toUpperCase()) return false;
      rest = rest.slice(tagMatch[0].length);
    }
    const bare = rest.replace(/\[[^\]]*\]/g, "");
    const idMatch = bare.match(/#([\w-]+)/);
    if (idMatch) {
      if (el.id !== idMatch[1]) return false;
    }
    const classRe = /\.([\w-]+)/g;
    let m;
    while ((m = classRe.exec(bare))) {
      if (!el.classList.contains(m[1])) return false;
    }
    const attrRe = /\[([\w-]+)(?:(\^?=)["']?([^"'\]]*)["']?)?\]/g;
    while ((m = attrRe.exec(rest))) {
      const val = el.getAttribute(m[1]);
      if (m[2] === "=") {
        if (val !== m[3]) return false;
      } else if (m[2] === "^=") {
        if (val === null || val.indexOf(m[3]) !== 0) return false;
      } else if (val === null) {
        return false;
      }
    }
    return true;
  });
}

function makeEl(tag, attrs) {
  const attributes = Object.assign({}, attrs || {});
  const classes = new Set(String(attributes.class || "").split(/\s+/).filter(Boolean));
  const listeners = {};
  const el = {
    tagName: String(tag).toUpperCase(),
    id: attributes.id || "",
    type: "",
    children: [],
    textContent: "",
    _rect: null,
    get className() { return Array.from(classes).join(" "); },
    set className(value) {
      classes.clear();
      String(value).split(/\s+/).filter(Boolean).forEach((c) => classes.add(c));
      attributes.class = Array.from(classes).join(" ");
    },
    classList: {
      add(name) { classes.add(name); attributes.class = Array.from(classes).join(" "); },
      remove(name) { classes.delete(name); attributes.class = Array.from(classes).join(" "); },
      contains(name) { return classes.has(name); },
      toggle(name, force) {
        const on = force === undefined ? !classes.has(name) : Boolean(force);
        if (on) classes.add(name); else classes.delete(name);
        attributes.class = Array.from(classes).join(" ");
        return on;
      },
    },
    setAttribute(name, value) {
      attributes[name] = String(value);
      if (name === "class") el.className = value;
      if (name === "id") el.id = String(value);
    },
    getAttribute(name) { return name in attributes ? attributes[name] : null; },
    removeAttribute(name) { delete attributes[name]; },
    addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
    removeEventListener(type, fn) {
      listeners[type] = (listeners[type] || []).filter((f) => f !== fn);
    },
    appendChild(child) {
      el.children.push(child);
      return child;
    },
    replaceChildren() {
      el.children.forEach((child) => {
        const at = elements.indexOf(child);
        if (at !== -1) elements.splice(at, 1);
      });
      el.children.length = 0;
    },
    click() { (listeners.click || []).forEach((fn) => fn({ type: "click", target: el, preventDefault() {} })); },
    focus() { doc.activeElement = el; },
    getBoundingClientRect() { return el._rect || { top: 0, height: 0 }; },
  };
  elements.push(el);
  return el;
}

doc.documentElement = makeEl("html", {});
doc.body = makeEl("body", {});
const header = makeEl("header", { class: "site-header" });
header._rect = { top: 0, height: 64 };
const trigger = makeEl("button", {
  id: "site-menu-btn", class: "site-menu-btn", "aria-haspopup": "dialog",
  "aria-controls": "site-sheet", "aria-expanded": "false",
  "aria-label": "Open menu", "data-i18n-aria": "menu.triggerAria",
});
const sheet = makeEl("div", {
  id: "site-sheet", class: "site-sheet is-closed", role: "dialog", "aria-modal": "true",
  "aria-label": "Site sections", "data-i18n-aria": "menu.sheetAria", "aria-hidden": "true",
});
const scrim = makeEl("div", {
  id: "site-sheet-scrim", class: "site-sheet-scrim is-closed", "aria-hidden": "true",
});
const closeBtn = makeEl("button", {
  id: "site-sheet-close", class: "site-sheet__close",
  "aria-label": "Close menu", "data-i18n-aria": "menu.closeAria",
});
const sheetTitle = makeEl("span", { class: "site-sheet__title", "data-i18n": "menu.sheetTitle" });
sheetTitle.textContent = "Menu";
const itemsList = makeEl("nav", {
  id: "site-sheet-items", class: "site-sheet__nav",
  "aria-label": "Menu sections", "data-i18n-aria": "menu.navAria",
});
makeEl("span", { class: "brand__name", "data-i18n": "brand.name" });
makeEl("span", { class: "site-sheet__license", "data-i18n": "footer.license" });
makeEl("span", { "data-i18n": "footer.github" });
makeEl("a", { class: "js-open-app", href: "./app/?lang=en" });

const langButtons = [];
[["en", true], ["uk", false], ["en", true], ["uk", false], ["en", true], ["uk", false]].forEach(([lang, active]) => {
  langButtons.push(makeEl("button", {
    class: "lang-toggle__btn" + (active ? " is-active" : ""),
    "data-lang": lang,
    "aria-pressed": active ? "true" : "false",
  }));
});

const NAV_KEYS = { guide: "nav.features", "safety-demo": "nav.safety", gallery: "nav.gallery", install: "nav.install" };
Object.keys(NAV_KEYS).forEach((id) => {
  makeEl("a", { class: "site-nav__link", href: "#" + id, "data-i18n": NAV_KEYS[id] });
});
const SECTION_TOPS = { guide: 500, "safety-demo": 900, gallery: 1400, install: 1900 };
Object.keys(SECTION_TOPS).forEach((id) => {
  const section = makeEl("section", { id });
  section._rect = { top: SECTION_TOPS[id], height: 300 };
});

const storage = {};
const scrollCalls = [];
let observerCallback = null;
const observed = [];
const win = {
  pageYOffset: 0,
  navigator: { languages: ["en-US"], language: "en-US" },
  localStorage: {
    getItem(key) { return key in storage ? storage[key] : null; },
    setItem(key, value) { storage[key] = String(value); },
  },
  scrollTo(options) { scrollCalls.push(options); },
  IntersectionObserver: function (cb) {
    observerCallback = cb;
    this.observe = (el) => { observed.push(el); };
  },
};

Site.initSite(doc, win);

function itemSnapshots() {
  return itemsList.children.map((btn) => ({
    section: btn.getAttribute("data-section"),
    icon: btn.children[0].textContent,
    label: btn.children[1].children[0].textContent,
    desc: btn.children[1].children[1].textContent,
    active: btn.classList.contains("is-active"),
    current: btn.getAttribute("aria-current"),
  }));
}

assert.strictEqual(itemsList.children.length, 4, "renders four sheet entries");
assert.deepStrictEqual(
  Site.SECTION_ITEMS.map((item) => item.id),
  ["guide", "safety-demo", "gallery", "install"],
  "SECTION_ITEMS covers the four real section ids"
);
assert.deepStrictEqual(
  Site.SECTION_ITEMS.map((item) => item.href),
  ["#guide", "#safety-demo", "#gallery", "#install"],
  "SECTION_ITEMS points at the real anchors"
);
const initialItems = itemSnapshots();
initialItems.forEach((item) => {
  assert.ok(item.icon && item.label && item.desc, "entry has icon, label and description");
});

assert.strictEqual(trigger.getAttribute("aria-expanded"), "false", "trigger starts collapsed");
assert.ok(sheet.classList.contains("is-closed"), "sheet starts closed");
assert.ok(scrim.classList.contains("is-closed"), "scrim starts closed");
assert.ok(!doc.body.classList.contains("is-sheet-open"), "body scroll starts unlocked");

trigger.click();
assert.strictEqual(trigger.getAttribute("aria-expanded"), "true", "trigger expands on open");
assert.ok(!sheet.classList.contains("is-closed"), "sheet opens");
assert.ok(!scrim.classList.contains("is-closed"), "scrim opens");
assert.ok(doc.body.classList.contains("is-sheet-open"), "background scroll locks");
assert.strictEqual(doc.activeElement, closeBtn, "focus moves into the sheet");
const openFocusId = doc.activeElement.id;

trigger.click();
assert.strictEqual(trigger.getAttribute("aria-expanded"), "false", "repeated tap collapses");
assert.ok(sheet.classList.contains("is-closed"), "sheet closes on repeated tap");
assert.ok(scrim.classList.contains("is-closed"), "scrim closes on repeated tap");
assert.ok(!doc.body.classList.contains("is-sheet-open"), "body scroll unlocks");
assert.strictEqual(doc.activeElement, trigger, "focus returns to trigger");

trigger.click();
closeBtn.click();
assert.ok(sheet.classList.contains("is-closed"), "close button closes sheet");
assert.strictEqual(trigger.getAttribute("aria-expanded"), "false", "close button resets trigger");
assert.strictEqual(doc.activeElement, trigger, "close button returns focus to trigger");

trigger.click();
scrim.click();
assert.ok(sheet.classList.contains("is-closed"), "scrim closes sheet");
assert.ok(!doc.body.classList.contains("is-sheet-open"), "scrim unlocks scroll");

trigger.click();
doc._listeners.keydown.forEach((fn) => fn({ key: "Escape" }));
assert.ok(sheet.classList.contains("is-closed"), "Escape closes sheet");
assert.strictEqual(trigger.getAttribute("aria-expanded"), "false", "Escape resets trigger");
assert.strictEqual(doc.activeElement, trigger, "Escape returns focus to trigger");

doc._listeners.keydown.forEach((fn) => fn({ key: "Escape" }));
assert.ok(sheet.classList.contains("is-closed"), "Escape while closed is a no-op");

trigger.click();
const guideItem = itemsList.children[0];
guideItem.click();
assert.ok(sheet.classList.contains("is-closed"), "item tap closes the sheet");
assert.strictEqual(trigger.getAttribute("aria-expanded"), "false", "item tap resets trigger");
assert.strictEqual(scrollCalls.length, 1, "item tap scrolls once");
assert.strictEqual(scrollCalls[0].behavior, "smooth", "item tap scrolls smoothly");
assert.strictEqual(scrollCalls[0].top, 500 - 64 - 8, "scroll accounts for sticky header");
const afterItem = itemSnapshots();
assert.ok(afterItem[0].active && afterItem[0].current === "location", "target item is active");
assert.ok(
  doc.querySelector('.site-nav__link[href="#guide"]').classList.contains("is-active"),
  "matching inline nav link is active"
);

assert.ok(typeof observerCallback === "function", "scrollspy observer wired");
assert.strictEqual(observed.length, 4, "scrollspy observes four sections");
observerCallback([{ isIntersecting: true, target: { id: "gallery" } }]);
const afterGallery = itemSnapshots();
assert.ok(afterGallery[2].active && afterGallery[0].active === false, "scrollspy moves sheet active item");
assert.ok(
  doc.querySelector('.site-nav__link[href="#gallery"]').classList.contains("is-active"),
  "scrollspy moves inline nav active link"
);
observerCallback([{ isIntersecting: true, target: { id: "guide" } }]);

const ukFooterButton = langButtons[5];
ukFooterButton.click();
assert.strictEqual(storage["gymTracker.siteLang"], "uk", "language persists from footer toggle");
assert.strictEqual(doc.documentElement.lang, "uk", "html lang switches to uk");
langButtons.forEach((btn) => {
  const isUk = btn.getAttribute("data-lang") === "uk";
  assert.strictEqual(btn.classList.contains("is-active"), isUk, "all toggles share active state");
  assert.strictEqual(btn.getAttribute("aria-pressed"), isUk ? "true" : "false", "all toggles share aria-pressed");
});
const ukItems = itemSnapshots();
assert.strictEqual(ukItems[0].label, Site.translate("uk", "nav.features"), "sheet label re-rendered in uk");
assert.strictEqual(ukItems[0].desc, Site.translate("uk", "menu.featuresDesc"), "sheet description re-rendered in uk");
assert.ok(ukItems[0].active, "active sheet item survives language re-render");
assert.strictEqual(trigger.getAttribute("aria-label"), Site.translate("uk", "menu.triggerAria"), "trigger aria label localized");
assert.strictEqual(closeBtn.getAttribute("aria-label"), Site.translate("uk", "menu.closeAria"), "close aria label localized");
assert.strictEqual(sheet.getAttribute("aria-label"), Site.translate("uk", "menu.sheetAria"), "sheet aria label localized");
assert.strictEqual(itemsList.getAttribute("aria-label"), Site.translate("uk", "menu.navAria"), "sheet nav aria label localized");
assert.strictEqual(sheetTitle.textContent, Site.translate("uk", "menu.sheetTitle"), "sheet title localized");

langButtons[0].click();
assert.strictEqual(storage["gymTracker.siteLang"], "en", "header toggle persists en");
assert.strictEqual(doc.documentElement.lang, "en", "html lang switches back to en");
const enItems = itemSnapshots();
assert.strictEqual(enItems[0].label, Site.translate("en", "nav.features"), "sheet label re-rendered in en");
assert.strictEqual(enItems[0].desc, Site.translate("en", "menu.featuresDesc"), "sheet description re-rendered in en");
assert.strictEqual(trigger.getAttribute("aria-label"), Site.translate("en", "menu.triggerAria"), "trigger aria label back to en");

process.stdout.write(JSON.stringify({
  ok: true,
  sectionIds: Site.SECTION_ITEMS.map((item) => item.id),
  sectionHrefs: Site.SECTION_ITEMS.map((item) => item.href),
  initialItems,
  openFocusId,
  scrollCall: scrollCalls[0],
  ukItems,
  enItems,
  storage,
}));
"""


@lru_cache(maxsize=1)
def _menu_probe() -> dict:
    result = subprocess.run(
        ["node", "-e", MENU_PROBE, str(PROJECT_ROOT)],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _dicts() -> dict[str, dict[str, str]]:
    return _site_probe()["dictionaries"]


class _SiteMarkupParser(HTMLParser):
    """Collects data-i18n bindings, aria/content bindings and untranslated text."""

    VOID = {"meta", "link", "br", "hr", "img", "input", "source", "area", "base", "col", "embed", "param", "track", "wbr"}
    RAW = {"script", "style", "code", "pre"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[dict] = []
        self.text_bindings: list[tuple[str, str]] = []
        self.aria_bindings: list[tuple[str, str | None]] = []
        self.content_bindings: list[tuple[str, str | None]] = []
        self.aria_labels_all: list[tuple[str | None, str | None]] = []
        self.untranslated_text: list[tuple[str, str]] = []
        self.ids: set[str] = set()

    def _open(self, tag: str, attrs: dict) -> None:
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if "aria-label" in attrs:
            self.aria_labels_all.append((attrs.get("data-i18n-aria"), attrs.get("aria-label")))
        if "data-i18n-aria" in attrs:
            self.aria_bindings.append((attrs["data-i18n-aria"], attrs.get("aria-label")))
        if "data-i18n-content" in attrs:
            self.content_bindings.append((attrs["data-i18n-content"], attrs.get("content")))
        translated = (
            any(frame["translated"] for frame in self.stack)
            or "data-i18n" in attrs
            or "data-brand-acronym" in attrs
        )
        raw = any(frame["raw"] for frame in self.stack) or tag in self.RAW
        self.stack.append(
            {
                "tag": tag,
                "key": attrs.get("data-i18n"),
                "translated": translated,
                "raw": raw,
                "text": [],
            }
        )

    def handle_starttag(self, tag, attrs):
        attr_map = {name: (value if value is not None else "") for name, value in attrs}
        self._open(tag, attr_map)
        if tag in self.VOID:
            self.stack.pop()

    def handle_startendtag(self, tag, attrs):
        attr_map = {name: (value if value is not None else "") for name, value in attrs}
        if "id" in attr_map:
            self.ids.add(attr_map["id"])
        if "aria-label" in attr_map:
            self.aria_labels_all.append((attr_map.get("data-i18n-aria"), attr_map.get("aria-label")))

    def handle_data(self, data):
        if not self.stack:
            return
        frame = self.stack[-1]
        if frame["key"]:
            frame["text"].append(data)
        if data.strip() and not frame["translated"] and not frame["raw"]:
            self.untranslated_text.append((frame["tag"], data.strip()))

    def handle_endtag(self, tag):
        while self.stack:
            frame = self.stack.pop()
            if frame["key"]:
                self.text_bindings.append((frame["key"], "".join(frame["text"])))
            if frame["tag"] == tag:
                break


@lru_cache(maxsize=1)
def _markup() -> _SiteMarkupParser:
    parser = _SiteMarkupParser()
    parser.feed(INDEX_HTML_PATH.read_text(encoding="utf-8"))
    parser.close()
    return parser


def _html() -> str:
    return INDEX_HTML_PATH.read_text(encoding="utf-8")


def _css() -> str:
    return STYLES_CSS_PATH.read_text(encoding="utf-8")


def _js() -> str:
    return SITE_JS_PATH.read_text(encoding="utf-8")


# ----------------------------------------------------------------- files / syntax
def test_site_files_exist_and_site_js_passes_node_syntax_check():
    for path in (INDEX_HTML_PATH, STYLES_CSS_PATH, SITE_JS_PATH):
        assert path.is_file(), path
        assert path.read_text(encoding="utf-8").strip(), path
    assert FAVICON_PATH.is_file() and FAVICON_PATH.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    result = subprocess.run(
        ["node", "--check", str(SITE_JS_PATH)],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


# ------------------------------------------------------- tokens / local-only assets
def test_site_uses_design_language_tokens_and_loads_only_local_assets():
    css = _css()
    html = _html()
    js = _js()

    for token in ("--bg: #0b1120;", "--surface: #131c31;", "--accent: #22d3ee;", "--radius: 14px;"):
        assert token in css, token

    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in html
    assert '<meta name="theme-color" content="#0b1120">' in html

    links = re.findall(r"<link\b[^>]*>", html)
    scripts = re.findall(r"<script\b[^>]*>", html)
    assert links == [
        '<link rel="canonical" href="{{PUBLIC_SITE_URL}}/">',
        '<link rel="stylesheet" href="./styles.css">',
        '<link rel="icon" type="image/png" href="./favicon.png">',
    ], links
    assert scripts == ['<script src="./site.js" defer>'], scripts
    assert re.findall(r"<script\b[^>]*>(.*?)</script>", html, re.S) == [""]

    for label, text in (("index.html", html), ("styles.css", css), ("site.js", js)):
        lowered = text.lower()
        for marker in (
            "http://cdn",
            "https://cdn",
            "//cdn.",
            "unpkg.com",
            "jsdelivr",
            "cdnjs",
            "fonts.googleapis",
            "fonts.gstatic",
            "google-analytics",
            "googletagmanager",
            "@import",
            "url(http",
        ):
            assert marker not in lowered, f"{marker!r} in {label}"

    for label, text in (("index.html", html), ("styles.css", css), ("site.js", js)):
        for url in URL_PATTERN.findall(text):
            cleaned = url.rstrip(").,;")
            assert cleaned.startswith(ALLOWED_EXTERNAL_URL_PREFIXES), f"{label}: unexpected external URL {url!r}"

    assert "innerHTML" not in js
    assert "eval(" not in js


# ------------------------------------------------------- dictionaries & translations
def test_site_dictionaries_have_key_parity_and_non_empty_en_and_uk_translations():
    probe = _site_probe()
    assert probe["supported"] == ["en", "uk"]
    assert probe["defaultLanguage"] == "en"
    dicts = probe["dictionaries"]
    assert sorted(dicts) == ["en", "uk"]

    en_keys = set(dicts["en"])
    uk_keys = set(dicts["uk"])
    assert en_keys == uk_keys
    assert len(en_keys) > 50, len(en_keys)

    for lang in ("en", "uk"):
        for key, value in dicts[lang].items():
            assert isinstance(value, str), f"{lang}:{key}"
            assert value.strip(), f"empty value {lang}:{key}"
            assert "{var}" not in value, f"unfilled placeholder {lang}:{key}"


def test_site_uk_translations_are_not_untranslated_placeholders():
    dicts = _dicts()
    for key in sorted(dicts["en"]):
        en_value = dicts["en"][key]
        uk_value = dicts["uk"][key]
        assert not CYRILLIC.search(en_value), f"en:{key} unexpectedly contains Cyrillic"
        for marker in ("TODO", "TRANSLATE", "Lorem", "[uk]", "FIXME"):
            assert marker.lower() not in uk_value.lower(), f"{marker} in uk:{key}"
            assert marker.lower() not in en_value.lower(), f"{marker} in en:{key}"
        if key in SAME_IN_BOTH:
            assert uk_value == en_value, key
        else:
            assert uk_value != en_value, f"uk:{key} is identical to English"
            assert CYRILLIC.search(uk_value), f"uk:{key} has no Ukrainian text: {uk_value!r}"


# ------------------------------------------------------- markup bindings / coverage
def test_site_markup_binds_every_visible_string_to_both_dictionaries():
    parser = _markup()
    dicts = _dicts()
    html = _html()

    assert '<html lang="en">' in html
    assert len(parser.text_bindings) > 40, len(parser.text_bindings)

    bound_keys: set[str] = set()
    for key, fallback in parser.text_bindings:
        assert key in dicts["en"], f"unknown data-i18n key {key}"
        assert key in dicts["uk"], f"unknown data-i18n key {key}"
        assert fallback.strip() == dicts["en"][key], f"fallback mismatch for {key}: {fallback!r}"
        bound_keys.add(key)

    for key, initial in parser.aria_bindings:
        assert key in dicts["en"] and key in dicts["uk"], key
        assert initial == dicts["en"][key], f"aria fallback mismatch for {key}: {initial!r}"
        assert not GLYPH_TOKEN.search(initial or ""), f"aria-label must not carry a glyph: {key}"
        bound_keys.add(key)

    for key, initial in parser.content_bindings:
        assert key in dicts["en"] and key in dicts["uk"], key
        assert initial == dicts["en"][key], f"content fallback mismatch for {key}: {initial!r}"
        bound_keys.add(key)

    assert set(parser.aria_labels_all) == set(parser.aria_bindings), parser.aria_labels_all

    assert bound_keys == set(dicts["en"]) - DYNAMIC_DICTIONARY_KEYS

    allowed_literals = {
        "EN", "UK", "🇬🇧", "🇺🇦", "free-exercise-db", "{{GYM_VERSION}}",
        "365+", "4", "100%", "1", "2", "3", "←", "→", "▾", "*",
        "✨", "🛡️", "⏱️", "📖", "🤖", "💾", "≡", "✕", "↗",
    }
    leftovers = [(tag, text) for tag, text in parser.untranslated_text if text not in allowed_literals]
    assert leftovers == [], f"visible text without data-i18n: {leftovers}"


# ------------------------------------------------------- required documentation & interactive site
def test_site_required_sections_and_documentation_present_in_both_languages():
    dicts = _dicts()
    html = _html()
    parser = _markup()
    en, uk = dicts["en"], dicts["uk"]

    for element_id in (
        "top",
        "hero-title",
        "showcase-img",
        "showcase-caption",
        "guide",
        "guide-title",
        "safety-demo",
        "safety-cards",
        "safety-status",
        "gallery",
        "gallery-track",
        "install",
        "install-title",
        "install-panel-iphone",
        "install-panel-android",
        "self-host",
        "self-host-drawer",
        "docker-title",
        "open-app",
        "copy-docker",
        "copy-feedback",
        "site-menu-btn",
        "site-sheet",
        "site-sheet-scrim",
        "site-sheet-close",
        "site-sheet-items",
    ):
        assert element_id in parser.ids, f"missing id={element_id}"

    # Technical Docker drawer must be collapsed by default (no `open` attribute).
    drawer_tag = re.search(r'<details\b[^>]*id="self-host-drawer"[^>]*>', html)
    assert drawer_tag, "missing #self-host-drawer"
    assert " open" not in drawer_tag.group(0), "Docker drawer must stay collapsed until clicked"

    # Hero: title/lead, primary Open App, GitHub link, footer release badge (no hero version pill).
    assert "Open App" in en["hero.openApp"]
    assert "Відкрити застосунок" in uk["hero.openApp"]
    assert "https://github.com/oleksii-klots/gart-gym-tracker" in html
    assert "version-badge" not in html
    assert "version-tag" in html

    # Interactive phone showcase: all 4 tabs and localized screenshots exist.
    for screen in ("workout", "session", "catalog", "history"):
        assert f'data-screen="{screen}"' in html
        for lang in ("en", "uk"):
            shot = SITE_DIR / "assets" / "screens" / lang / f"{screen}.png"
            assert shot.is_file() and shot.stat().st_size > 10_000, f"missing/tiny screenshot {shot}"

    # Interactive joint safety demo & swipeable exercise gallery assets exist.
    for zone in ("shoulder", "knee", "lower_back", "elbow_wrist"):
        assert f'data-zone="{zone}"' in html
    exercise_root = SITE_DIR / "assets" / "exercises"
    exercise_dirs = sorted(p.name for p in exercise_root.iterdir() if p.is_dir())
    assert exercise_dirs == sorted(EXPECTED_ILLUSTRATION_IDS), (
        "showcase exercises must be self-contained under site/assets/exercises/ with the twelve "
        "generated illustration ids"
    )
    for ex_id in EXPECTED_ILLUSTRATION_IDS:
        assert (exercise_root / ex_id / "0.webp").is_file(), ex_id
        assert (exercise_root / ex_id / "1.webp").is_file(), ex_id

    # Install on iPhone & Android, explicit iOS protection note.
    for key in (
        "install.title",
        "install.intro",
        "install.iphone.tab",
        "install.iphone.step1",
        "install.iphone.step2",
        "install.iphone.step3",
        "install.android.tab",
        "install.android.step1",
        "install.android.step2",
        "install.android.step3",
    ):
        assert en[key].strip() and uk[key].strip(), key
    en_install = " ".join(en[k] for k in en if k.startswith("install."))
    uk_install = " ".join(uk[k] for k in uk if k.startswith("install."))
    assert "protected" in en_install and "Share" in en_install and "Add to Home Screen" in en_install
    assert "захищає" in uk_install and "Поділитися" in uk_install and "початковий екран" in uk_install
    assert "Install app" in en["install.android.step2"] and "Встановити застосунок" in uk["install.android.step2"]

    # Bento highlights cover all core product capabilities in both languages.
    for stem in ("generate", "restrictions", "timers", "catalog", "coach", "backup"):
        assert en[f"guide.{stem}.title"].strip() and en[f"guide.{stem}.body"].strip(), stem
        assert uk[f"guide.{stem}.title"].strip() and uk[f"guide.{stem}.body"].strip(), stem

    # Docker quickstart + clipped snippet + transfer guide (inside collapsed drawer).
    for key in (
        "docker.summaryTitle",
        "docker.intro",
        "docker.snippetTitle",
        "docker.copy",
        "docker.copyAria",
        "docker.runTitle",
        "docker.step1",
        "docker.step2",
        "docker.step3",
        "docker.transferTitle",
        "docker.transferDockerToPhone",
        "docker.transferPhoneToDocker",
    ):
        assert en[key].strip() and uk[key].strip(), key
    snippet = re.search(r'<code id="docker-snippet">(.*?)</code>', html, re.S)
    assert snippet, "missing #docker-snippet"
    assert snippet.group(1) == EXPECTED_DOCKER_SNIPPET
    assert "ghcr.io/oleksii-klots/gart-gym-tracker:{{GYM_VERSION}}" in snippet.group(1)
    assert "/data/gym.db" in snippet.group(1)
    assert '<code class="inline-code">docker compose up -d</code>' in html

    # Footer: minimal single row keeps MIT + free-exercise-db + GitHub attribution;
    # the acronym line and footer Open App link are gone.
    assert "MIT" in en["footer.license"] and "License" in en["footer.license"]
    assert "MIT" in uk["footer.license"] and "Ліцензія" in uk["footer.license"]
    footer = html[html.index('<footer class="site-footer">'):html.index("</footer>")]
    assert "free-exercise-db" in footer and "https://github.com/yuhonas/free-exercise-db" in footer
    assert "https://github.com/oleksii-klots/gart-gym-tracker" in footer
    assert 'class="site-footer__row"' in footer
    assert 'data-i18n="footer.license"' in footer and "blob/main/LICENSE" in footer
    assert "brand-acronym--footer" not in footer
    assert "data-brand-acronym" not in footer
    assert "./app/" not in footer and "js-open-app" not in footer


def test_site_ships_twelve_ai_watercolor_illustration_pairs_with_bilingual_copy():
    exercise_root = SITE_DIR / "assets" / "exercises"
    exercise_dirs = sorted(p.name for p in exercise_root.iterdir() if p.is_dir())
    assert exercise_dirs == sorted(EXPECTED_ILLUSTRATION_IDS)

    files = sorted(
        p.relative_to(exercise_root).as_posix()
        for p in exercise_root.rglob("*")
        if p.is_file()
    )
    expected_files = sorted(
        f"{ex_id}/{frame}" for ex_id in EXPECTED_ILLUSTRATION_IDS for frame in ("0.webp", "1.webp")
    )
    assert files == expected_files, "site must contain only the twelve illustration pairs"
    for ex_id in EXPECTED_ILLUSTRATION_IDS:
        for frame in ("0.webp", "1.webp"):
            path = exercise_root / ex_id / frame
            assert path.is_file() and path.stat().st_size > 0, path
            assert path.read_bytes()[:4] == b"RIFF", f"{path} is not a WebP container"
            assert b"WEBP" in path.read_bytes()[:16], f"{path} is not a WebP image"

    probe = _site_probe()
    assert probe["gallery"] == [dict(item) for item in EXPECTED_GALLERY_EXERCISES]

    dicts = _dicts()
    en, uk = dicts["en"], dicts["uk"]
    assert en["gallery.kicker"] == "AI-generated watercolor illustrations"
    assert uk["gallery.kicker"] == "Акварельні ілюстрації, згенеровані ШІ"
    assert en["gallery.title"] == "Dual-frame form illustrations"
    assert uk["gallery.title"] == "Парні ілюстрації техніки"
    assert en["gallery.sub"] == (
        "Swipe through exercises and tap any card to flip between Start and End positions."
    )
    assert uk["gallery.sub"] == (
        "Гортай вправи та торкайся картки, щоб перемкнути початкову й кінцеву позицію."
    )
    assert en["menu.galleryDesc"] == "AI-generated watercolor start and end form illustrations"
    assert uk["menu.galleryDesc"] == "Акварельні AI-ілюстрації початку й кінця вправ"

    for key in ("gallery.prevAria", "gallery.nextAria", "gallery.frameStart", "gallery.frameEnd", "gallery.flip"):
        assert en[key].strip() and uk[key].strip(), key

    en_gallery_copy = " ".join(
        value for key, value in en.items()
        if key.startswith("gallery.") or key == "menu.galleryDesc"
    )
    uk_gallery_copy = " ".join(
        value for key, value in uk.items()
        if key.startswith("gallery.") or key == "menu.galleryDesc"
    )
    assert "illustration" in en_gallery_copy.lower()
    assert "ілюстрац" in uk_gallery_copy.lower()
    assert "photo" not in en_gallery_copy.lower()
    assert "фото" not in uk_gallery_copy.lower()

    for source in (_js(), _html()):
        assert "Real library photos" not in source
        assert "Реальні фото каталогу" not in source


def test_site_ai_illustration_disclaimer_is_footnoted_and_explained_in_footer():
    dicts = _dicts()
    en, uk = dicts["en"], dicts["uk"]
    html = _html()

    assert "AI-generated" in en["footer.aiDisclaimer"]
    assert "not guaranteed technique" in en["footer.aiDisclaimer"]
    assert "згенеровані ШІ" in uk["footer.aiDisclaimer"]
    assert "не гарантована техніка" in uk["footer.aiDisclaimer"]
    for key in ("footer.aiDisclaimer", "footer.aiDisclaimerLink"):
        assert en[key].strip() and uk[key].strip(), key

    footer = html[html.index('<footer class="site-footer">'):html.index("</footer>")]
    assert 'id="ai-disclaimer"' in footer
    assert 'data-i18n="footer.aiDisclaimer"' in footer
    assert html.count('href="#ai-disclaimer"') == 2, "both gallery and safety subtitles carry the disclaimer asterisk link"
    assert html.count('class="footnote-ref"') == 2
    assert html.count('data-i18n-aria="footer.aiDisclaimerLink"') == 2
    assert "ai-disclaimer" in _markup().ids


def test_pwa_install_icons_and_favicon_match_app_logo():
    import struct

    def png_dims(path: Path) -> tuple[int, int]:
        raw = path.read_bytes()
        assert raw[:8] == b"\x89PNG\r\n\x1a\n", path
        w, h = struct.unpack(">II", raw[16:24])
        return w, h

    icons_dir = PROJECT_ROOT / "static" / "icons"
    assert png_dims(icons_dir / "icon-192.png") == (192, 192)
    assert png_dims(icons_dir / "icon-512.png") == (512, 512)
    assert png_dims(icons_dir / "icon-maskable-512.png") == (512, 512)
    assert png_dims(FAVICON_PATH) == (192, 192)
    assert png_dims(SITE_DIR / "assets" / "logo.png") == (256, 256)
    # Regenerated from logo.png (rich cyan emblem, far larger than old 1.2-4.2 KB placeholders).
    assert (icons_dir / "icon-192.png").stat().st_size > 15_000
    assert (icons_dir / "icon-512.png").stat().st_size > 50_000
    assert (icons_dir / "icon-maskable-512.png").stat().st_size > 40_000
    assert FAVICON_PATH.read_bytes() == (icons_dir / "icon-192.png").read_bytes()
    assert (SITE_DIR / "assets" / "logo.png").read_bytes() == (icons_dir / "logo.png").read_bytes()


def test_gart_brand_acronym_and_manifest_short_name(built_bundle):
    html = _html()
    js = _js()
    dicts = _dicts()
    assert dicts["en"]["brand.name"] == "GART"
    assert dicts["uk"]["brand.name"] == "GART"
    assert "GART: Gym Tracker & Coach" in dicts["en"]["meta.title"]
    assert "GART: Трекер і тренер" in dicts["uk"]["meta.title"]
    assert html.count("data-brand-acronym") == 1
    assert "brand-acronym--footer" not in html
    assert "<strong>G</strong>ym · <strong>A</strong>daptive · <strong>R</strong>outine · <strong>T</strong>racker" in html
    assert "**" not in html
    assert "BRAND_ACRONYM" in js and "renderAcronyms" in js
    assert "Генератор" in js and "Аналітика" in js and "Результат" in js and "Тренування" in js

    out = built_bundle["out"]
    manifest = json.loads((out / "app" / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["short_name"] == "GART"
    assert manifest["name"] == "GART: Gym Tracker & Coach"


# ------------------------------------------------------- version placeholder contract
def test_site_version_tokens_are_placeholders_ready_for_build_injection():
    html = _html()
    js = _js()
    css = _css()

    assert "version-badge" not in html
    assert 'class="version-tag" data-version="{{GYM_VERSION}}">{{GYM_VERSION}}</span>' in html
    assert 'class="sheet-version" data-version="{{GYM_VERSION}}">{{GYM_VERSION}}</span>' in html

    snippet = re.search(r'<code id="docker-snippet">(.*?)</code>', html, re.S)
    assert snippet and "ghcr.io/oleksii-klots/gart-gym-tracker:{{GYM_VERSION}}" in snippet.group(1)
    assert html.count("{{GYM_VERSION}}") >= 3

    assert "{{GYM_VERSION}}" not in js
    assert "{{GYM_VERSION}}" not in css

    for path, text in ((INDEX_HTML_PATH, html), (STYLES_CSS_PATH, css), (SITE_JS_PATH, js)):
        match = HARDCODED_VERSION.search(text)
        assert match is None, f"hardcoded release tag in {path.name}: {match.group(0) if match else ''}"


# ------------------------------------------------------- app handoff separation
def test_site_open_app_cta_hands_off_language_without_loading_app_runtime():
    html = _html()
    js = _js()
    dicts = _dicts()

    assert re.search(r'<a\b[^>]*id="open-app"[^>]*data-open-app[^>]*href="\./app/\?lang=en"', html), "Open App anchor contract"
    assert 'href="./app/?lang=en"' in html
    assert "./app/?lang=" in js

    hrefs = re.findall(r'href="([^"]*)"', html)
    app_hrefs = [href for href in hrefs if "app" in href and href.startswith(".")]
    assert app_hrefs and all(h == "./app/?lang=en" for h in app_hrefs), app_hrefs
    assert _site_probe()["hrefs"] == {"en": "./app/?lang=en", "uk": "./app/?lang=uk"}

    for lang in ("en", "uk"):
        assert dicts[lang]["hero.openApp"].strip()

    combined = (html + "\n" + js).lower()
    for forbidden in ("pyodide", ".wasm", "starter-gym.db", "new worker", "importscripts", "xmlhttprequest", "serviceworker.register"):
        assert forbidden not in combined, forbidden
    assert "fetch(" not in js
    assert "preload" not in html.lower()
    assert "prefetch" not in html.lower()
    assert "manifest" not in html.lower()


# ------------------------------------------------------- language resolution & persistence
def test_site_language_switcher_persists_choice_and_resolves_first_visit():
    probe = _site_probe()
    assert probe["storageKey"] == "gymTracker.siteLang"
    assert probe["resolve"] == {
        "storedUk": "uk",
        "storedEn": "en",
        "invalidStoredFallsThrough": "uk",
        "ukLocale": "uk",
        "plainUk": "uk",
        "ukFromLanguageOnly": "uk",
        "enLocale": "en",
        "otherLocale": "en",
        "empty": "en",
        "stringLanguages": "uk",
    }
    storage = probe["storage"]
    assert storage["storedAfter"] == "uk"
    assert storage["storedValues"] == {"gymTracker.siteLang": "uk"}
    assert storage["readStored"] == "uk"
    assert storage["invalidStored"] is None
    assert storage["throwingRead"] is None
    assert storage["storeThrowing"] is False
    assert "Unsupported site language" in storage["storeInvalid"]
    assert "Unknown site translation key" in probe["translateUnknown"]
    assert probe["translateUk"] == _dicts()["uk"]["hero.openApp"]

    html = _html()
    js = _js()
    en_button = re.search(r'<button\b[^>]*data-lang="en"[^>]*>', html)
    uk_button = re.search(r'<button\b[^>]*data-lang="uk"[^>]*>', html)
    assert en_button and uk_button
    assert 'class="lang-toggle__btn is-active"' in en_button.group(0)
    assert 'aria-pressed="true"' in en_button.group(0)
    assert 'aria-pressed="false"' in uk_button.group(0)
    assert 'data-i18n-aria="lang.aria"' in html
    assert re.search(r'<button[^>]*data-lang="en"[^>]*>.*🇬🇧.*EN.*</button>', html)
    assert re.search(r'<button[^>]*data-lang="uk"[^>]*>.*🇺🇦.*UK.*</button>', html)
    assert html.count('data-lang="en"') == 3 and html.count('data-lang="uk"') == 3
    assert html.count('data-i18n-aria="lang.aria"') == 3

    assert "root.lang = safe" in js
    assert 'btn.setAttribute("aria-pressed", isCurrent ? "true" : "false")' in js
    assert 'btn.classList.toggle("is-active", isCurrent)' in js
    assert "w.localStorage.setItem(STORAGE_KEY, next)" in js
    assert "global.GymSite = GymSite" in js


# ------------------------------------------------------- header, sheet, ECG contract
def test_site_header_ships_ecg_accent_and_bottom_sheet_menu_with_class_state():
    html = _html()
    css = _css()

    header = html[:html.index("</header>")]
    ecg = re.search(r'<svg class="brand-ecg"[^>]*>.*?</svg>', header, re.S)
    assert ecg, "missing header ECG SVG"
    ecg_tag = ecg.group(0)
    for attr in ('viewBox="0 0 28 14"', 'width="26"', 'height="14"', 'aria-hidden="true"'):
        assert attr in ecg_tag, attr
    assert '<path d="M1 8 H6 L8 3 L11 12 L13 6 L15 8 H27"/>' in ecg_tag
    assert header.index('class="brand-ecg"') > header.index('data-i18n="brand.name"')
    assert header.index('class="brand-ecg"') < header.index("</a>", header.index('class="brand"'))

    assert ".brand-ecg path {" in css and "stroke: #22d3ee;" in css
    assert "animation: brand-ecg-draw 2.6s" in css and "@keyframes brand-ecg-draw" in css
    brand_ecg_block = css[css.index(".brand-ecg {"):css.index(".brand-ecg path")]
    assert "pointer-events: none;" in brand_ecg_block
    reduced = css[css.index("@media (prefers-reduced-motion: reduce)"):]
    assert ".brand-ecg path" in reduced and "animation: none" in reduced and "stroke-dashoffset: 0" in reduced

    trigger = re.search(r'<button\b[^>]*id="site-menu-btn"[^>]*>', html)
    assert trigger, "missing #site-menu-btn"
    for attr in (
        'type="button"',
        'aria-haspopup="dialog"',
        'aria-controls="site-sheet"',
        'aria-expanded="false"',
        'data-i18n-aria="menu.triggerAria"',
    ):
        assert attr in trigger.group(0), attr
    assert ">≡</button>" in html

    sheet = re.search(r'<div\b[^>]*id="site-sheet"[^>]*>', html)
    assert sheet, "missing #site-sheet"
    sheet_tag = sheet.group(0)
    for attr in (
        'class="site-sheet is-closed"',
        'role="dialog"',
        'aria-modal="true"',
        'data-i18n-aria="menu.sheetAria"',
        'tabindex="-1"',
    ):
        assert attr in sheet_tag, attr
    assert " hidden" not in sheet_tag, "sheet must not rely on the hidden attribute"
    scrim = re.search(r'<div\b[^>]*id="site-sheet-scrim"[^>]*>', html)
    assert scrim and 'class="site-sheet-scrim is-closed"' in scrim.group(0)
    assert 'id="site-sheet-close"' in html and 'data-i18n-aria="menu.closeAria"' in html
    assert 'id="site-sheet-items"' in html and 'data-i18n-aria="menu.navAria"' in html
    assert "site-sheet__item" not in html, "sheet entries are rendered from SECTION_ITEMS by site.js"

    closed_block = re.search(r"\.site-sheet\.is-closed\s*\{(.*?)\}", css, re.S)
    assert closed_block, "missing .site-sheet.is-closed rule"
    for decl in ("transform: translateY(102%)", "opacity: 0", "pointer-events: none"):
        assert decl in closed_block.group(1), decl
    scrim_closed = re.search(r"\.site-sheet-scrim\.is-closed\s*\{(.*?)\}", css, re.S)
    assert scrim_closed and "opacity: 0" in scrim_closed.group(1) and "pointer-events: none" in scrim_closed.group(1)
    assert "body.is-sheet-open { overflow: hidden; }" in css
    assert '.site-menu-btn[aria-expanded="true"]' in css

    # Below 860 px: header language toggle hidden, menu trigger visible.
    assert ".site-header .lang-toggle { display: none; }" in css
    assert ".site-menu-btn {" in css
    # At >= 860 px: inline nav + header toggle visible, trigger and sheet hidden.
    desktop = css[css.index("@media (min-width: 860px)"):]
    assert ".site-nav { display: inline-flex; }" in desktop
    assert ".site-header .lang-toggle { display: inline-flex; }" in desktop
    assert ".site-menu-btn { display: none; }" in desktop
    assert ".site-sheet,\n  .site-sheet-scrim { display: none; }" in desktop

    # Horizontal overflow guards for the compact footer and fixed sheet.
    assert "overflow-x: hidden;" in css
    footer_row = re.search(r"\.site-footer__row\s*\{(.*?)\}", css, re.S)
    assert footer_row and "flex-wrap: wrap;" in footer_row.group(1)
    sheet_block = re.search(r"\.site-sheet\s*\{(.*?)\}", css, re.S)
    assert sheet_block and "max-width: 100%;" in sheet_block.group(1)
    assert "env(safe-area-inset-bottom)" in css


def test_site_sheet_menu_opens_closes_navigates_and_syncs_language():
    probe = _menu_probe()
    dicts = _dicts()
    assert probe["ok"] is True
    assert probe["sectionIds"] == ["guide", "safety-demo", "gallery", "install"]
    assert probe["sectionHrefs"] == ["#guide", "#safety-demo", "#gallery", "#install"]
    assert len(probe["initialItems"]) == 4
    for item, item_id in zip(probe["initialItems"], probe["sectionIds"]):
        assert item["section"] == item_id
        assert item["icon"].strip()
        assert item["label"].strip()
        assert item["desc"].strip()
    labels = {item["section"]: item["label"] for item in probe["initialItems"]}
    assert labels == {
        "guide": dicts["en"]["nav.features"],
        "safety-demo": dicts["en"]["nav.safety"],
        "gallery": dicts["en"]["nav.gallery"],
        "install": dicts["en"]["nav.install"],
    }
    assert [item["desc"] for item in probe["initialItems"]] == [
        dicts["en"]["menu.featuresDesc"],
        dicts["en"]["menu.safetyDesc"],
        dicts["en"]["menu.galleryDesc"],
        dicts["en"]["menu.installDesc"],
    ]
    assert [item["icon"] for item in probe["initialItems"]] == ["✨", "🛡️", "📖", "📱"]
    assert probe["openFocusId"] == "site-sheet-close"
    assert probe["scrollCall"] == {"top": 428, "behavior": "smooth"}
    assert [item["label"] for item in probe["ukItems"]] == [
        dicts["uk"]["nav.features"],
        dicts["uk"]["nav.safety"],
        dicts["uk"]["nav.gallery"],
        dicts["uk"]["nav.install"],
    ]
    assert [item["desc"] for item in probe["ukItems"]] == [
        dicts["uk"]["menu.featuresDesc"],
        dicts["uk"]["menu.safetyDesc"],
        dicts["uk"]["menu.galleryDesc"],
        dicts["uk"]["menu.installDesc"],
    ]
    assert probe["ukItems"][0]["active"] is True
    assert [item["label"] for item in probe["enItems"]] == [
        dicts["en"]["nav.features"],
        dicts["en"]["nav.safety"],
        dicts["en"]["nav.gallery"],
        dicts["en"]["nav.install"],
    ]
    assert probe["storage"] == {"gymTracker.siteLang": "en"}


# ------------------------------------------------------- copy button contract
def test_site_copy_button_copies_exact_snippet_with_localized_feedback():
    html = _html()
    js = _js()
    en, uk = _dicts()["en"], _dicts()["uk"]

    button = re.search(r'<button\b[^>]*id="copy-docker"[^>]*>', html)
    assert button, "missing #copy-docker"
    tag = button.group(0)
    assert 'type="button"' in tag
    assert 'data-i18n="docker.copy"' in tag
    assert 'data-i18n-aria="docker.copyAria"' in tag
    assert ">📋 Copy</button>" in html

    feedback = re.search(r'<p\b[^>]*id="copy-feedback"[^>]*>', html)
    assert feedback, "missing #copy-feedback"
    assert 'role="status"' in feedback.group(0)
    assert 'aria-live="polite"' in feedback.group(0)
    assert "hidden" in feedback.group(0)

    for key in ("docker.copy", "docker.copyAria", "docker.copied", "docker.copiedFeedback", "docker.copyFailed"):
        assert en[key].strip() and uk[key].strip(), key
    assert en["docker.copy"].startswith("📋 ") and "Copy" in en["docker.copy"]
    assert uk["docker.copy"].startswith("📋 ") and "Копіювати" in uk["docker.copy"]
    assert "Copied" in en["docker.copied"] and "Скопійовано" in uk["docker.copied"]
    assert "Copied" in en["docker.copiedFeedback"] and "Скопійовано" in uk["docker.copiedFeedback"]
    assert en["docker.copyFailed"] != uk["docker.copyFailed"]

    assert "writeText" in js and "clipboard" in js
    assert "execCommand" in js
    assert "code.textContent" in js
    for key in ("docker.copied", "docker.copiedFeedback", "docker.copyFailed", "docker.copy", "docker.copyAria"):
        assert f'"{key}"' in js

    copy_probe = _site_probe()["copy"]
    assert copy_probe["copyOk"] is True
    assert copy_probe["clipboard"] == ["snippet text"]
    assert copy_probe["copyReject"]
    assert copy_probe["legacyReject"]


# ------------------------------------------------------- mobile layout CSS guards
def test_site_css_scrolls_code_blocks_internally_for_mobile_layouts():
    css = _css()
    block = re.search(r"\.code-block\s*\{(.*?)\}", css, re.S)
    assert block, ".code-block rule"
    body = block.group(1)
    assert "overflow-x: auto" in body
    assert "max-width: 100%" in body
    code_block = re.search(r"\.code-block code\s*\{(.*?)\}", css, re.S)
    assert code_block and "white-space: pre" in code_block.group(1)

    assert "[hidden] { display: none; }" in css
    grid = re.search(r"\.site-main\s*\{(.*?)\}", css, re.S)
    assert grid and "max-width: 1120px" in grid.group(1)
    assert "@media (min-width: 720px)" in css
    assert "@media (min-width: 960px)" in css


# ============================================================ combined build (§4.1)
BUILD_VERSION = "v9.9.9-pages"
CI_PATH = PROJECT_ROOT / ".github" / "workflows" / "ci.yml"
DEPLOY_SITE_WORKFLOW_PATH = PROJECT_ROOT / ".github" / "workflows" / "deploy-site.yml"
RELEASE_WORKFLOW_PATH = PROJECT_ROOT / ".github" / "workflows" / "release.yml"
SITE_ONLY_WORKFLOW_PATH = PROJECT_ROOT / ".github" / "workflows" / "deploy-site-only.yml"
WRANGLER_PATH = PROJECT_ROOT / "wrangler.json"
SETUP_GUIDE_PATH = PROJECT_ROOT / "docs" / "deployment.md"
README_PATH = PROJECT_ROOT / "README.md"


@pytest.fixture(scope="session")
def built_bundle(tmp_path_factory):
    """One real combined build of ``<out>/`` (docs at ``/`` + offline app at ``/app/``)."""
    out = tmp_path_factory.mktemp("pages-build") / "pages"
    summary = build_static.build(
        version=BUILD_VERSION,
        out=out,
        cache_dir=build_static.DEFAULT_CACHE_DIR,
        site_url="https://example.test/",
    )
    assert (out / "app").is_dir(), summary
    return {"out": out, "summary": summary}


def _parse_headers(text: str) -> dict[str, dict[str, str]]:
    """Parse Cloudflare Workers Static Assets ``_headers`` into {path: {header: value}}."""
    rules: dict[str, dict[str, str]] = {}
    current: str | None = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line[0].isspace():
            assert current is not None, f"header line without a path rule: {line!r}"
            name, sep, value = line.strip().partition(":")
            assert sep == ":" and name.strip() and value.strip(), f"malformed header line: {line!r}"
            assert name.strip() not in rules[current], f"duplicate header {name!r} for {current}"
            rules[current][name.strip()] = value.strip()
        else:
            assert line.startswith("/"), f"rule path must start with '/': {line!r}"
            current = line.strip()
            assert current not in rules, f"duplicate rule path {current!r}"
            rules[current] = {}
    assert rules, "no _headers rules found"
    return rules


def test_combined_build_emits_docs_at_root_offline_app_under_app_and_headers(built_bundle):
    out = built_bundle["out"]
    for relative in (
        "index.html",
        "styles.css",
        "site.js",
        "favicon.png",
        "_headers",
        "app/index.html",
        "app/sw.js",
        "app/manifest.webmanifest",
        "app/starter-gym.db",
        "app/static/app.js",
        "app/runtime/pyodide.js",
    ):
        assert (out / relative).is_file(), relative
    assert not (out / "runtime").exists()

    root_html = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="./styles.css"' in root_html
    assert 'src="./site.js"' in root_html
    # The public docs bundle is not the app shell: its URLs carry no release query.
    assert 'site.js?v=' not in root_html
    assert 'static/app.js' not in root_html
    assert 'href="./app/?lang=en"' in root_html
    assert (out / "site.js").read_bytes() == (PROJECT_ROOT / "site" / "site.js").read_bytes()
    assert (out / "styles.css").read_bytes() == (PROJECT_ROOT / "site" / "styles.css").read_bytes()
    assert built_bundle["summary"]["links_checked"] > 0
    assert built_bundle["summary"]["bundle"]["files"] < build_static.MAX_FILE_COUNT


def test_combined_build_bakes_release_version_into_site_html_and_docker_snippet(built_bundle):
    out = built_bundle["out"]
    html = (out / "index.html").read_text(encoding="utf-8")
    source = (PROJECT_ROOT / "site" / "index.html").read_text(encoding="utf-8")

    assert "{{GYM_VERSION}}" in source
    assert "{{GYM_VERSION}}" not in html
    assert "{{PUBLIC_SITE_URL}}" in source
    assert "{{PUBLIC_SITE_URL}}" not in html
    assert '<link rel="canonical" href="https://example.test/">' in html
    assert '<meta property="og:url" content="https://example.test/">' in html
    assert "https://example.test//" not in html
    assert "version-badge" not in html
    assert f'class="version-tag" data-version="{BUILD_VERSION}">{BUILD_VERSION}</span>' in html
    snippet = re.search(r'<code id="docker-snippet">(.*?)</code>', html, re.S)
    assert snippet, "missing #docker-snippet"
    assert f"image: ghcr.io/oleksii-klots/gart-gym-tracker:{BUILD_VERSION}" in snippet.group(1)

    app_html = (out / "app" / "index.html").read_text(encoding="utf-8")
    assert f'window.GYM_VERSION = "{BUILD_VERSION}"' in app_html
    manifest = json.loads((out / "app" / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["version"] == BUILD_VERSION
    sw = (out / "app" / "sw.js").read_text(encoding="utf-8")
    assert f'const APP_VERSION = "{BUILD_VERSION}"' in sw

    for path in (
        out / "index.html",
        out / "site.js",
        out / "styles.css",
        out / "app" / "index.html",
        out / "app" / "manifest.webmanifest",
        out / "app" / "sw.js",
    ):
        assert "{{GYM_VERSION}}" not in path.read_text(encoding="utf-8"), path


def test_combined_build_emits_cloudflare_headers_cache_directives(built_bundle):
    headers = _parse_headers((built_bundle["out"] / "_headers").read_text(encoding="utf-8"))

    no_cache_paths = (
        "/",
        "/index.html",
        "/styles.css",
        "/site.js",
        "/app/",
        "/app/index.html",
        "/app/sw.js",
        "/app/manifest.webmanifest",
        "/app/static/*.js",
        "/app/static/*.css",
    )
    for path in no_cache_paths:
        assert headers[path]["Cache-Control"] == "no-cache", path
    assert headers["/app/sw.js"]["Service-Worker-Allowed"] == "/app/"
    assert [p for p, rules in headers.items() if "Service-Worker-Allowed" in rules] == [
        "/app/sw.js"
    ]
    for path in ("/app/static/exercises/*", "/app/runtime/*"):
        assert headers[path]["Cache-Control"] == "public, max-age=31536000, immutable", path


def test_cloudflare_pages_limits_fail_at_25_mib_file_and_20000_file_count(tmp_path):
    assert build_static.MAX_FILE_BYTES == 25 * 1024 * 1024
    assert build_static.MAX_FILE_COUNT == 20_000

    root = tmp_path / "bundle"
    root.mkdir()
    (root / "ok.bin").write_bytes(b"ok")
    oversized = root / "oversized.bin"
    with open(oversized, "wb") as handle:
        handle.truncate(build_static.MAX_FILE_BYTES)

    with pytest.raises(build_static.BuildError, match="25 MiB") as excinfo:
        build_static.enforce_file_size_cap(root)
    message = str(excinfo.value)
    assert "oversized.bin" in message
    assert "not strictly smaller" in message
    oversized.unlink()
    assert build_static.enforce_file_size_cap(root)[0] == "ok.bin"

    count_root = tmp_path / "many"
    count_root.mkdir()
    for index in range(build_static.MAX_FILE_COUNT):
        (count_root / f"f{index}.txt").touch()
    assert build_static.enforce_file_count_limit(count_root, build_static.MAX_FILE_COUNT + 1) == (
        build_static.MAX_FILE_COUNT
    )
    with pytest.raises(build_static.BuildError, match="20,000"):
        build_static.enforce_file_count_limit(count_root)


def test_combined_build_has_zero_broken_relative_links(built_bundle):
    out = built_bundle["out"]
    assert build_static.validate_internal_links(out) > 0

    for page in (out / "index.html", out / "app" / "index.html"):
        markup = page.read_text(encoding="utf-8")
        for value in re.findall(r'(?:href|src)="([^"]+)"', markup):
            if value.startswith(("#", "http://", "https://", "//", "mailto:")):
                continue
            path_part = value.split("?", 1)[0].split("#", 1)[0]
            if not path_part:
                continue
            if path_part.startswith("/"):
                target = (out / path_part.lstrip("/")).resolve()
            else:
                target = (page.parent / path_part).resolve()
            if path_part.endswith("/") or target.is_dir():
                assert (target / "index.html").is_file(), f"{page.name}: {value}"
            else:
                assert target.is_file(), f"{page.name}: {value}"


def test_broken_relative_link_fails_validation_and_names_target(tmp_path):
    root = tmp_path / "bundle"
    (root / "app").mkdir(parents=True)
    (root / "app" / "index.html").write_text("<p>app</p>", encoding="utf-8")
    (root / "index.html").write_text(
        '<a href="./app/missing/?lang=en">broken</a>', encoding="utf-8"
    )

    with pytest.raises(build_static.BuildError, match="broken internal link") as excinfo:
        build_static.validate_internal_links(root)
    message = str(excinfo.value)
    assert "./app/missing/?lang=en" in message
    assert "index.html" in message


# ============================================================ CI workflow contract (§4.1)
def _indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _fold_block(lines: list[str], *, literal: bool) -> str:
    non_empty = [line for line in lines if line.strip()]
    if not non_empty:
        return ""
    indent = min(_indent_of(line) for line in non_empty)
    dedented = [line[indent:] if line.strip() else "" for line in lines]
    if literal:
        return "\n".join(dedented).strip()
    return " ".join(part.strip() for part in dedented).strip()


def _scalar(value: str, body: list[str]) -> str:
    value = value.strip()
    if value in ("|", "|-", "|+", ">", ">-", ">+"):
        return _fold_block(body, literal=value.startswith("|"))
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _parse_mapping(body: list[str], indent: int) -> dict[str, str]:
    mapping: dict[str, str] = {}
    prefix = " " * indent
    pattern = re.compile(rf"^{prefix}([A-Za-z0-9_-]+):(?:\s+(.*))?$")
    index = 0
    while index < len(body):
        match = pattern.match(body[index])
        if not match:
            index += 1
            continue
        key = match.group(1)
        value = (match.group(2) or "").strip()
        index += 1
        collected: list[str] = []
        while index < len(body) and (not body[index].strip() or _indent_of(body[index]) > indent):
            collected.append(body[index])
            index += 1
        mapping[key] = _scalar(value, collected)
    return mapping


def _parse_steps(body: list[str]) -> list[dict]:
    items: list[dict] = []
    current: dict | None = None
    for line in body:
        if line.startswith("      - "):
            current = {"first": line[len("      - "):], "lines": []}
            items.append(current)
        elif current is not None and line.strip():
            current["lines"].append(line)

    steps: list[dict] = []
    key_re = re.compile(r"^        ([A-Za-z0-9_-]+):(?:\s+(.*))?$")
    for item in items:
        block = ["        " + item["first"]] + item["lines"]
        step: dict = {}
        index = 0
        while index < len(block):
            match = key_re.match(block[index])
            if not match:
                index += 1
                continue
            key = match.group(1)
            value = (match.group(2) or "").strip()
            index += 1
            collected: list[str] = []
            while index < len(block) and (not block[index].strip() or _indent_of(block[index]) > 8):
                collected.append(block[index])
                index += 1
            if key in ("with", "env"):
                step[key] = _parse_mapping(collected, 10)
            else:
                step[key] = _scalar(value, collected)
        steps.append(step)
    return steps


def _parse_job(lines: list[str]) -> dict:
    job: dict = {"steps": []}
    sections: list[dict] = []
    current: dict | None = None
    for line in lines:
        match = re.match(r"^    ([A-Za-z0-9_-]+):(?:\s+(.*))?$", line)
        if match:
            current = {"key": match.group(1), "value": (match.group(2) or "").strip(), "body": []}
            sections.append(current)
        elif current is not None:
            current["body"].append(line)

    for section in sections:
        key = section["key"]
        if key == "steps":
            job["steps"] = _parse_steps(section["body"])
        elif key in ("permissions", "env"):
            job[key] = _parse_mapping(section["body"], 6)
        elif key == "needs":
            value = section["value"]
            if value.startswith("["):
                job["needs"] = [
                    part.strip().strip("'\"")
                    for part in value.strip("[]").split(",")
                    if part.strip()
                ]
            else:
                job["needs"] = [
                    line.strip()[2:].strip().strip("'\"")
                    for line in section["body"]
                    if line.strip().startswith("- ")
                ]
        else:
            job[key] = _scalar(section["value"], section["body"])
    return job


def _workflow_jobs(path: Path) -> dict[str, dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(index for index, line in enumerate(lines) if line.rstrip() == "jobs:")
    blocks: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines[start + 1:]:
        if line and not line.startswith(" "):
            break
        match = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if match:
            current = match.group(1)
            blocks[current] = [line]
        elif current is not None:
            blocks[current].append(line)
    return {name: _parse_job(block) for name, block in blocks.items()}


@lru_cache(maxsize=1)
def _ci_jobs() -> dict[str, dict]:
    return _workflow_jobs(CI_PATH)


@lru_cache(maxsize=1)
def _site_only_jobs() -> dict[str, dict]:
    return _workflow_jobs(SITE_ONLY_WORKFLOW_PATH)


def _eval_workflow_if(expression: str, *, event_name: str, ref: str) -> bool:
    expr = expression.strip()
    expr = expr.replace("github.event_name", "event_name").replace("github.ref", "ref")
    expr = re.sub(r"startsWith\(([^,]+),\s*([^)]+)\)", r"(\1).startswith(\2)", expr)
    expr = re.sub(r"(?<![=!<>])!(?!=)", " not ", expr)
    expr = expr.replace("&&", " and ").replace("||", " or ")
    return bool(eval(expr, {"__builtins__": {}}, {"event_name": event_name, "ref": ref}))


def _strip_uses_comment(uses: str) -> str:
    """Drop the trailing `# vX.Y.Z` release-tag comment from a `uses:` value."""
    return uses.split("#", 1)[0].strip()


def _assert_pinned_uses(uses: str, expected_action: str) -> None:
    ref = _strip_uses_comment(uses)
    action, sep, sha = ref.partition("@")
    assert sep and action == expected_action, f"expected {expected_action}, got {uses!r}"
    assert re.fullmatch(r"[0-9a-f]{40}", sha), (
        f"{expected_action} must be pinned to a 40-hex commit SHA, got {uses!r}"
    )


def _step_uses_action(step: dict, expected_action: str) -> bool:
    uses = step.get("uses")
    if not uses:
        return False
    ref = _strip_uses_comment(uses)
    action, sep, _ = ref.partition("@")
    if not sep or action != expected_action:
        return False
    _assert_pinned_uses(uses, expected_action)
    return True


def _job_runs(job: dict, *, event_name: str, ref: str) -> bool:
    condition = job.get("if")
    if condition is None:
        return True
    return _eval_workflow_if(condition, event_name=event_name, ref=ref)


def test_wrangler_json_configures_existing_gart_worker_assets_only():
    assert WRANGLER_PATH.is_file(), "wrangler.json is missing"
    config = json.loads(WRANGLER_PATH.read_text(encoding="utf-8"))

    assert set(config) == {"name", "compatibility_date", "assets"}
    assert config["name"] == "gart"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", config["compatibility_date"])
    assert config["compatibility_date"] == "2026-12-17"
    assert config["assets"] == {
        "directory": "./dist/pages",
        "html_handling": "auto-trailing-slash",
        "not_found_handling": "none",
    }
    for forbidden in ("main", "routes", "vars", "kv_namespaces", "d1_databases", "r2_buckets"):
        assert forbidden not in config, forbidden
    assert "//" not in WRANGLER_PATH.read_text(encoding="utf-8").replace("://", ""), "wrangler.json must be plain JSON"

    for path in (RELEASE_WORKFLOW_PATH, DEPLOY_SITE_WORKFLOW_PATH):
        text = path.read_text(encoding="utf-8")
        assert "scripts/patch_wrangler.py" in text, path.name
        assert '--name "${CF_WORKER_NAME}"' in text, path.name
        assert '"name": "gart"' not in text, "workflows must not hard-code the Worker name"


# ============================================================ setup docs contract (§4.1)
def test_deployment_guide_documents_worker_token_secrets_access_and_rollback():
    assert SETUP_GUIDE_PATH.is_file(), "docs/deployment.md is missing"
    assert not (PROJECT_ROOT / "docs" / "cloudflare-pages.md").exists(), "legacy Pages guide still present"
    guide = SETUP_GUIDE_PATH.read_text(encoding="utf-8")
    for required in (
        "gart",
        "wrangler.json",
        "./dist/pages",
        "auto-trailing-slash",
        "_headers",
        "Workers Scripts: Edit",
        "CLOUDFLARE_API_TOKEN",
        "CLOUDFLARE_ACCOUNT_ID",
        "Settings → Secrets and variables → Actions",
        "Bypass Everyone",
        "v*",
        "Cloudflare Access",
        "rollback",
        "deploy-site",
        "release.yml",
        "deploy-site.yml",
        "production",
        "CF_WORKER_NAME",
        "PUBLIC_SITE_URL",
        "## 6. Rollback",
        "## 7. On-demand site deploys",
    ):
        assert required in guide, f"setup guide missing {required!r}"

    lowered = guide.lower()
    assert "pull request" in lowered and "never deploy" in lowered
    assert "wrangler rollback" in lowered
    assert "deployments" in lowered
    assert "#7-on-demand-site-deploys" in guide
    assert "gh secret list" not in guide
    assert "--repo" not in guide

    # Owner-specific infrastructure must stay out of the generic guide.
    legacy_pages_project = "gym-" + "tracker-ai"
    owner_repo_slug = "oleksii" + "-klots/" + "gym-" + "tracker"
    assert legacy_pages_project not in guide
    assert owner_repo_slug not in guide
    assert "CLOUDFLARE_PAGES_PROJECT" not in guide
    assert "Cloudflare Pages" not in guide
    rfc1918 = re.compile(
        r"\b(?:10(?:\.\d{1,3}){3}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}|192\.168(?:\.\d{1,3}){2})\b"
    )
    assert rfc1918.search(guide) is None, "guide must not contain an RFC1918 address"
    assert re.search(r"\.workers\.dev", guide) is None
    assert re.search(r"\.cloudflareaccess\.com", guide) is None
    assert re.search(r"\.pp\.ua", guide) is None
    assert re.search(r"\.pages\.dev", guide) is None
    assert "https://" not in guide.replace("https://<your-hostname>/", "")
    assert "ssh " not in guide
    assert "scp " not in guide
    assert "/opt/" not in guide
    assert re.search(r"\b[0-9a-f]{32}\b", guide) is None, "guide must not contain an account id literal"
    assert re.search(r"\b[A-Za-z0-9_-]{40}\b", guide) is None, "guide must not contain a token literal"


def test_deployment_guide_documents_on_demand_site_deploy_path():
    guide = SETUP_GUIDE_PATH.read_text(encoding="utf-8")
    assert "## 7. On-demand site deploys" in guide
    assert "## 8." not in guide
    section = guide.split("## 7. On-demand site deploys", 1)[1]
    for required in (
        ".github/workflows/deploy-site.yml",
        "workflow_dispatch",
        "Actions → Deploy site",
        "version",
        "vX.Y.Z",
        "--site-url",
        "PUBLIC_SITE_URL",
        "combined",
        "/app/",
        "production",
        "Worker rollback",
    ):
        assert required in section, f"on-demand deploy guide missing {required!r}"
    assert "no Docker image" in section
    assert "no GitHub Release" in section
    assert "no new `v*` app tag" in section
    assert "site-v*" not in section
    assert "deploy-site-only" not in section


def test_readme_links_to_deployment_guide():
    readme = README_PATH.read_text(encoding="utf-8")
    assert "[docs/deployment.md](docs/deployment.md)" in readme
    assert "docs/cloudflare-pages.md" not in readme
    assert "Cloudflare Workers" in readme
    assert ".github/workflows/release.yml" in readme
    assert ".github/workflows/deploy-site.yml" in readme
    assert "Actions → Deploy site" in readme
    assert "CF_WORKER_NAME" in readme
    assert "PUBLIC_SITE_URL" in readme
    assert "production" in readme
    assert "Cloudflare Pages" not in readme
    assert "Deploy Site" not in readme
    assert ".github/workflows/deploy-site-only.yml" not in readme
    assert "site-v*" not in readme


def test_landing_license_labels_in_footer_and_sheet_link_repository_license():
    html = _html()
    license_url = "https://github.com/oleksii-klots/gart-gym-tracker/blob/main/LICENSE"

    class _LicenseLinkParser(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=True)
            self.entries: list[dict[str, str]] = []
            self.current: dict[str, str] | None = None
            self.text: list[str] = []

        def handle_starttag(self, tag, attrs):
            attr_map = {name: (value or "") for name, value in attrs}
            if attr_map.get("data-i18n") == "footer.license":
                self.current = {"tag": tag, **attr_map}

        def handle_data(self, data):
            if self.current is not None:
                self.text.append(data)

        def handle_endtag(self, tag):
            if self.current is not None:
                self.entries.append({**self.current, "text": "".join(self.text).strip()})
                self.current = None
                self.text = []

    parser = _LicenseLinkParser()
    parser.feed(html)
    assert len(parser.entries) == 2, "footer and mobile-sheet MIT labels"
    by_class = {entry["class"]: entry for entry in parser.entries}
    assert set(by_class) == {"site-footer__legal", "site-sheet__license"}
    for entry in by_class.values():
        assert entry["tag"] == "a"
        assert entry["href"] == license_url
        assert entry["target"] == "_blank"
        assert "noopener" in entry["rel"] and "noreferrer" in entry["rel"]
        assert entry["text"] == "MIT License."

    footer = html[html.index('<footer class="site-footer">'):html.index("</footer>")]
    assert f'<a class="site-footer__legal" data-i18n="footer.license" href="{license_url}"' in footer
    sheet = html[
        html.index('<div class="site-sheet__footer">'):html.index('<span class="sheet-version"')
    ]
    assert f'<a class="site-sheet__license" data-i18n="footer.license" href="{license_url}"' in sheet
