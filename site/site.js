/* GART: Gym Tracker & Coach — 2026 Public Landing Page script.
 * Handles EN/UK i18n with browser auto-detection, bold-initial acronym
 * rendering, interactive phone showcase, 4-zone joint-safety preview,
 * swipeable dual-frame exercise gallery, install switcher, and Docker copy. */
(function (global) {
  "use strict";

  const STORAGE_KEY = "gymTracker.siteLang";
  const SUPPORTED = ["en", "uk"];
  const DEFAULT_LANGUAGE = "en";
  const DEFAULT_LANG = DEFAULT_LANGUAGE;

  const BRAND_ACRONYM = {
    en: { prefix: "GART", words: ["Gym", "Adaptive", "Routine", "Tracker"] },
    uk: { prefix: "ГАРТ", words: ["Генератор", "Аналітика", "Результат", "Тренування"] },
  };

  const STRINGS = {
    en: {
      "meta.title": "GART: Gym Tracker & Coach — Smart Offline Strength Workouts",
      "meta.description": "Adaptive strength workout generator & session log — with an optional AI coach.",
      "brand.name": "GART",
      "nav.aria": "Primary navigation",
      "nav.features": "Features",
      "nav.safety": "Joint Safety",
      "nav.gallery": "Exercises",
      "nav.install": "Install",
      "nav.openApp": "🚀 Open App",
      "lang.aria": "Language",
      "menu.triggerAria": "Open menu",
      "menu.closeAria": "Close menu",
      "menu.sheetTitle": "Menu",
      "menu.sheetAria": "Site sections",
      "menu.navAria": "Menu sections",
      "menu.featuresDesc": "Smart rotation, templates and 4 joint-safe zones",
      "menu.safetyDesc": "Tap a sore joint and watch risky lifts swap",
      "menu.galleryDesc": "AI-generated watercolor start and end form illustrations",
      "menu.installDesc": "Install GART on your phone in seconds",
      "hero.badge": "Free · Works Offline · No Account",
      "hero.title": "Smart strength workouts that protect your joints.",
      "hero.lead": "Adaptive strength workout generator & session log — with an optional AI coach. 365+ exercises with form photos, built-in rest timers, and 100% private offline storage on your phone.",
      "hero.openApp": "🚀 Open App",
      "hero.installCta": "📱 Install on Phone",
      "stats.exercises": "Exercises",
      "stats.zones": "Joint Zones",
      "stats.offline": "Offline & Private",
      "showcase.aria": "App screens",
      "showcase.tabWorkout": "🏋️ Workout",
      "showcase.tabSession": "✓ Session",
      "showcase.tabCatalog": "📖 Catalog",
      "showcase.tabHistory": "🕘 History",
      "showcase.capWorkout": "Generate fresh workouts tailored to your split and today's joint limits.",
      "showcase.capSession": "Check off sets with built-in rest countdowns, elapsed timer, and feel rating.",
      "showcase.capCatalog": "Browse 365+ exercises with muscle filters, difficulty levels, and risk markers.",
      "showcase.capHistory": "Review past workouts, track body weight and duration, or repeat any session.",
      "showcase.altWorkout": "GART workout generator screen",
      "showcase.altSession": "GART active session screen",
      "showcase.altCatalog": "GART exercise catalog screen",
      "showcase.altHistory": "GART workout history screen",
      "features.kicker": "Built for the gym floor",
      "features.title": "Everything you need between sets — nothing in your way",
      "guide.generate.title": "Smart Rotation & Templates",
      "guide.generate.body": "Builds balanced workouts with compound minimums and fresh rotation every session — use saved templates or build a quick Custom Day.",
      "guide.restrictions.title": "4 Joint Safety Zones",
      "guide.restrictions.body": "Toggle Shoulder, Knee, Lower back, or Elbow/Wrist whenever something feels tight. Risky movements are filtered out automatically.",
      "guide.timers.title": "Rest & Workout Timers",
      "guide.timers.body": "One-tap rest countdowns with −15 s / +15 s adjusters plus a live session stopwatch that logs your duration when you finish.",
      "guide.catalog.title": "365+ Exercises & Form Steps",
      "guide.catalog.body": "Search by muscle, equipment, or level with start/end photos, step-by-step instructions, and room to add your own exercises.",
      "guide.coach.title": "Optional AI Coach",
      "guide.coach.body": "Want AI technique tips, safe swaps, or workout tweaks? Paste your own API key in Settings — or leave it off and train 100% offline.",
      "guide.backup.title": "Private & 1-Tap Backups",
      "guide.backup.body": "Your workouts stay on your phone with zero accounts. Export or import your complete backup file anytime in Settings.",
      "safety.kicker": "Interactive preview",
      "safety.title": "Tap a sore joint. Watch your workout adapt.",
      "safety.sub": "Try toggling any restriction below — risky lifts swap instantly to joint-friendly alternatives from the real library.",
      "safety.zonesAria": "Joint restriction zones",
      "safety.zone.shoulder": "Shoulder",
      "safety.zone.knee": "Knee",
      "safety.zone.lower_back": "Lower back",
      "safety.zone.elbow_wrist": "Elbow / wrist",
      "safety.statusNone": "No restrictions active — showing standard lineup.",
      "safety.statusActive": "Protecting {zones} — {count} swapped to joint-safe alternatives.",
      "safety.badgeRisk": "⚠ Loads {zone}",
      "safety.badgeSafe": "✓ Safe swap",
      "gallery.kicker": "AI-generated watercolor illustrations",
      "gallery.title": "Dual-frame form illustrations",
      "gallery.sub": "Swipe through exercises and tap any card to flip between Start and End positions.",
      "gallery.prevAria": "Previous exercises",
      "gallery.nextAria": "Next exercises",
      "gallery.frameStart": "Start",
      "gallery.frameEnd": "End",
      "gallery.flip": "🔄 Flip position",
      "install.kicker": "No App Store needed",
      "install.title": "Install on your phone in 10 seconds",
      "install.intro": "Add GART to your Home Screen so it launches full-screen and works even in a basement gym with zero signal.",
      "install.platformAria": "Phone platform",
      "install.iphone.tab": "🍎 iPhone (Safari)",
      "install.android.tab": "🤖 Android (Chrome)",
      "install.iphone.step1": "Tap Open App below in Safari on your iPhone.",
      "install.iphone.step2": "Tap the Share button at the bottom of Safari and choose Add to Home Screen.",
      "install.iphone.step3": "Tap Add. Launching from your Home Screen icon keeps your saved workout history protected — Safari can clear ordinary tabs after a week, while an installed Home Screen app keeps its own storage.",
      "install.android.step1": "Tap Open App below in Chrome on your Android phone.",
      "install.android.step2": "Open the browser menu (⋮) and tap Install app or Add to Home screen.",
      "install.android.step3": "Confirm Install. GART opens full-screen from your Home Screen and works offline anytime.",
      "install.cta": "🚀 Open App Now",
      "docker.summaryTitle": "🐳 Self-Host with Docker & Data Transfer",
      "docker.summarySub": "Optional — for homelabs, Docker users, and moving gym.db backups",
      "docker.intro": "Prefer hosting on your own server or homelab? Run the same release image with Docker Compose on port 8099.",
      "docker.snippetTitle": "docker-compose.yml",
      "docker.copy": "📋 Copy",
      "docker.copied": "✅ Copied",
      "docker.copyAria": "Copy docker-compose.yml snippet",
      "docker.copiedFeedback": "Copied to clipboard.",
      "docker.copyFailed": "Could not copy automatically — select the text manually.",
      "docker.runTitle": "Quick start",
      "docker.step1": "Save the snippet above as docker-compose.yml in an empty folder.",
      "docker.step2": "Create a data directory next to it and run",
      "docker.step3": "Open http://localhost:8099 in your browser.",
      "docker.transferTitle": "Move gym.db between Docker & phone",
      "docker.transferDockerToPhone": "Docker → phone: export gym.db in Settings → Backup & Restore, then import that file inside the phone app.",
      "docker.transferPhoneToDocker": "Phone → Docker: export gym.db from your phone, then import it in the Docker web UI (or replace ./data/gym.db while stopped).",
      "footer.github": "GitHub",
      "footer.license": "MIT License.",
      "footer.aiDisclaimer": "* Exercise illustrations are AI-generated and show an example of the movement (two key positions) — not guaranteed technique. The app's written instructions and your own form/coach take priority.",
      "footer.aiDisclaimerLink": "Read the AI illustration disclaimer",
    },
    uk: {
      "meta.title": "GART: Трекер і тренер — Розумні силові тренування офлайн",
      "meta.description": "Генератор силових тренувань і щоденник занять — із ШІ-тренером за бажанням.",
      "brand.name": "GART",
      "nav.aria": "Основна навігація",
      "nav.features": "Можливості",
      "nav.safety": "Суглоби",
      "nav.gallery": "Вправи",
      "nav.install": "Встановити",
      "nav.openApp": "🚀 Відкрити",
      "lang.aria": "Мова",
      "menu.triggerAria": "Відкрити меню",
      "menu.closeAria": "Закрити меню",
      "menu.sheetTitle": "Меню",
      "menu.sheetAria": "Розділи сайту",
      "menu.navAria": "Розділи меню",
      "menu.featuresDesc": "Розумна ротація, шаблони та 4 зони безпеки суглобів",
      "menu.safetyDesc": "Торкнись чутливого суглоба — ризиковані вправи заміняться",
      "menu.galleryDesc": "Акварельні AI-ілюстрації початку й кінця вправ",
      "menu.installDesc": "Встанови GART на телефон за кілька секунд",
      "hero.badge": "Безкоштовно · Офлайн · Без акаунта",
      "hero.title": "Розумні силові тренування, що бережуть твої суглоби.",
      "hero.lead": "Генератор силових тренувань і щоденник занять — із ШІ-тренером за бажанням. 365+ вправ із фото техніки, вбудовані таймери та 100% приватне збереження на телефоні.",
      "hero.openApp": "🚀 Відкрити застосунок",
      "hero.installCta": "📱 Встановити на телефон",
      "stats.exercises": "Вправ",
      "stats.zones": "Зони суглобів",
      "stats.offline": "Офлайн і приватно",
      "showcase.aria": "Екрани застосунку",
      "showcase.tabWorkout": "🏋️ Тренування",
      "showcase.tabSession": "✓ Заняття",
      "showcase.tabCatalog": "📖 Каталог",
      "showcase.tabHistory": "🕘 Історія",
      "showcase.capWorkout": "Генеруй свіжі тренування під свій спліт і поточні обмеження суглобів.",
      "showcase.capSession": "Відмічай підходи з таймером відпочинку, секундоміром і оцінкою самопочуття.",
      "showcase.capCatalog": "Шукай серед 365+ вправ за м'язами, рівнем складності та маркерами ризику.",
      "showcase.capHistory": "Переглядай минулі заняття, динаміку ваги тіла або повторюй будь-яке тренування.",
      "showcase.altWorkout": "Екран генератора тренувань GART",
      "showcase.altSession": "Екран активного заняття GART",
      "showcase.altCatalog": "Екран каталогу вправ GART",
      "showcase.altHistory": "Екран історії тренувань GART",
      "features.kicker": "Створено для залу",
      "features.title": "Усе потрібне між підходами — і нічого зайвого",
      "guide.generate.title": "Розумна ротація та шаблони",
      "guide.generate.body": "Збалансовані тренування з базовими вправами без нудних повторів — обирай шаблони або збирай «Свій день».",
      "guide.restrictions.title": "4 зони безпеки суглобів",
      "guide.restrictions.body": "Вмикай Плече, Коліно, Поперек або Лікоть/зап'ястя, коли є дискомфорт — ризиковані вправи відфільтруються автоматично.",
      "guide.timers.title": "Таймери відпочинку та заняття",
      "guide.timers.body": "Відлік відпочинку в один дотик із кнопками −15 с / +15 с і таймер тривалості всього тренування.",
      "guide.catalog.title": "365+ вправ і техніка виконання",
      "guide.catalog.body": "Пошук за м'язами, обладнанням і рівнем, покрокова техніка, парні фото та можливість додавати власні вправи.",
      "guide.coach.title": "Опціональний AI-тренер",
      "guide.coach.body": "Потрібні AI-підказки щодо техніки чи замін? Вкажи власний API-ключ у Налаштуваннях — або тренуйся повністю офлайн без нього.",
      "guide.backup.title": "Приватність і бекап в 1 дотик",
      "guide.backup.body": "Дані зберігаються лише на твоєму пристрої без акаунтів. Експортуй або імпортуй файл резервної копії у будь-який момент.",
      "safety.kicker": "Інтерактивна перевірка",
      "safety.title": "Торкнись чутливого суглоба — тренування адаптується",
      "safety.sub": "Натисни будь-яке обмеження нижче: ризиковані вправи миттєво заміняться безпечними альтернативами з реального каталогу.",
      "safety.zonesAria": "Зони обмежень суглобів",
      "safety.zone.shoulder": "Плече",
      "safety.zone.knee": "Коліно",
      "safety.zone.lower_back": "Поперек",
      "safety.zone.elbow_wrist": "Лікоть / зап'ястя",
      "safety.statusNone": "Обмеження вимкнені — показано стандартний набір вправ.",
      "safety.statusActive": "Захист ({zones}) — замінено вправ: {count}.",
      "safety.badgeRisk": "⚠ Навантажує: {zone}",
      "safety.badgeSafe": "✓ Безпечна заміна",
      "gallery.kicker": "Акварельні ілюстрації, згенеровані ШІ",
      "gallery.title": "Парні ілюстрації техніки",
      "gallery.sub": "Гортай вправи та торкайся картки, щоб перемкнути початкову й кінцеву позицію.",
      "gallery.prevAria": "Попередні вправи",
      "gallery.nextAria": "Наступні вправи",
      "gallery.frameStart": "Початок",
      "gallery.frameEnd": "Кінець",
      "gallery.flip": "🔄 Змінити фазу",
      "install.kicker": "Без App Store та Play Market",
      "install.title": "Встанови на телефон за 10 секунд",
      "install.intro": "Додай GART на екран «Додому» — він відкриватиметься на весь екран і працюватиме навіть у підвальному залі без зв'язку.",
      "install.platformAria": "Платформа телефону",
      "install.iphone.tab": "🍎 iPhone (Safari)",
      "install.android.tab": "🤖 Android (Chrome)",
      "install.iphone.step1": "Натисни «Відкрити застосунок» нижче в Safari на iPhone.",
      "install.iphone.step2": "Натисни кнопку «Поділитися» внизу Safari та обери «На початковий екран».",
      "install.iphone.step3": "Натисни «Додати». Запуск з іконки на екрані «Додому» захищає збережену історію тренувань — Safari може очистити звичайні вкладки через тиждень, а встановлений застосунок зберігає дані постійно.",
      "install.android.step1": "Натисни «Відкрити застосунок» нижче в Chrome на Android.",
      "install.android.step2": "Відкрий меню браузера (⋮) і натисни «Встановити застосунок» або «Додати на головний екран».",
      "install.android.step3": "Підтвердь встановлення. GART відкриватиметься на весь екран і працюватиме офлайн.",
      "install.cta": "🚀 Відкрити застосунок",
      "docker.summaryTitle": "🐳 Власний сервер у Docker і перенесення даних",
      "docker.summarySub": "Опціонально — для homelab, Docker та обміну резервними копіями gym.db",
      "docker.intro": "Хочеш запускати на власному сервері? Той самий релізний образ працює через Docker Compose на порту 8099.",
      "docker.snippetTitle": "docker-compose.yml",
      "docker.copy": "📋 Копіювати",
      "docker.copied": "✅ Скопійовано",
      "docker.copyAria": "Копіювати фрагмент docker-compose.yml",
      "docker.copiedFeedback": "Скопійовано в буфер обміну.",
      "docker.copyFailed": "Не вдалося скопіювати автоматично — виділи текст вручну.",
      "docker.runTitle": "Швидкий запуск",
      "docker.step1": "Збережи фрагмент вище як docker-compose.yml у порожній теці.",
      "docker.step2": "Створи поруч теку data і виконай",
      "docker.step3": "Відкрий http://localhost:8099 у браузері.",
      "docker.transferTitle": "Перенесення gym.db між Docker і телефоном",
      "docker.transferDockerToPhone": "Docker → телефон: експортуй gym.db у Налаштуваннях → Резервна копія та імпортуй файл у застосунку на телефоні.",
      "docker.transferPhoneToDocker": "Телефон → Docker: експортуй gym.db з телефону та імпортуй у веб-інтерфейсі Docker (або заміни ./data/gym.db після зупинки контейнера).",
      "footer.github": "GitHub",
      "footer.license": "Ліцензія MIT.",
      "footer.aiDisclaimer": "* Ілюстрації вправ згенеровані ШІ й показують приклад руху (дві ключові позиції) — не гарантована техніка. Пріоритет мають текстові інструкції в застосунку та підказки тренера.",
      "footer.aiDisclaimerLink": "Прочитати пояснення щодо AI-ілюстрацій",
    },
  };

  /* Real exercises and real risk-zone pairings from the shipped library. */
  const SAFETY_SLOTS = [
    {
      zone: "shoulder",
      risky: {
        id: "Barbell_Guillotine_Bench_Press",
        en: "Barbell Guillotine Bench Press",
        uk: "Жим штанги до шиї (гільйотина)",
        metaEn: "Chest · Barbell · Intermediate",
        metaUk: "Груди · Штанга · Середній",
      },
      safe: {
        id: "Cable_Chest_Press",
        en: "Cable Chest Press",
        uk: "Жим на блоці (груди)",
        metaEn: "Chest · Cable · Beginner",
        metaUk: "Груди · Блок · Початківець",
      },
    },
    {
      zone: "knee",
      risky: {
        id: "Barbell_Lunge",
        en: "Barbell Lunge",
        uk: "Випади зі штангою",
        metaEn: "Quads · Barbell · Intermediate",
        metaUk: "Квадрицепс · Штанга · Середній",
      },
      safe: {
        id: "Narrow_Stance_Leg_Press",
        en: "Narrow Stance Leg Press",
        uk: "Жим ногами вузькою постановкою",
        metaEn: "Quads · Machine · Intermediate",
        metaUk: "Квадрицепс · Тренажер · Середній",
      },
    },
    {
      zone: "lower_back",
      risky: {
        id: "Barbell_Deadlift",
        en: "Barbell Deadlift",
        uk: "Станова тяга",
        metaEn: "Back · Barbell · Intermediate",
        metaUk: "Спина · Штанга · Середній",
      },
      safe: {
        id: "Close-Grip_Front_Lat_Pulldown",
        en: "Close-Grip Front Lat Pulldown",
        uk: "Тяга верхнього блока вузьким хватом",
        metaEn: "Back · Cable · Beginner",
        metaUk: "Спина · Блок · Початківець",
      },
    },
    {
      zone: "elbow_wrist",
      risky: {
        id: "Barbell_Curl",
        en: "Barbell Curl",
        uk: "Згинання рук зі штангою",
        metaEn: "Biceps · Barbell · Beginner",
        metaUk: "Біцепс · Штанга · Початківець",
      },
      safe: {
        id: "Cable_Hammer_Curls_-_Rope_Attachment",
        en: "Cable Hammer Curls (Rope)",
        uk: "Молоткові згинання на блоці з канатом",
        metaEn: "Biceps · Cable · Beginner",
        metaUk: "Біцепс · Блок · Початківець",
      },
    },
  ];

  const GALLERY_EXERCISES = [
    {
      id: "Barbell_Deadlift",
      en: "Barbell Deadlift",
      uk: "Станова тяга",
      badgesEn: ["Back", "Barbell", "Intermediate"],
      badgesUk: ["Спина", "Штанга", "Середній"],
    },
    {
      id: "Arnold_Dumbbell_Press",
      en: "Arnold Dumbbell Press",
      uk: "Жим Арнольда",
      badgesEn: ["Shoulders", "Dumbbell", "Intermediate"],
      badgesUk: ["Плечі", "Гантелі", "Середній"],
    },
    {
      id: "Chin-Up",
      en: "Chin-Up",
      uk: "Підтягування зворотним хватом",
      badgesEn: ["Back", "Bodyweight", "Beginner"],
      badgesUk: ["Спина", "Власна вага", "Початківець"],
    },
    {
      id: "Barbell_Bench_Press_-_Medium_Grip",
      en: "Barbell Bench Press - Medium Grip",
      uk: "Жим штанги лежачи середнім хватом",
      badgesEn: ["Chest", "Barbell", "Beginner"],
      badgesUk: ["Груди", "Штанга", "Початківець"],
    },
    {
      id: "Barbell_Lunge",
      en: "Barbell Lunge",
      uk: "Випад зі штангою",
      badgesEn: ["Quads", "Barbell", "Intermediate"],
      badgesUk: ["Квадрицепс", "Штанга", "Середній"],
    },
    {
      id: "Decline_Crunch",
      en: "Decline Crunch",
      uk: "Скручування на похилій лаві",
      badgesEn: ["Abs", "Bodyweight", "Intermediate"],
      badgesUk: ["Прес", "Власна вага", "Середній"],
    },
  ];

  const SCREENS = {
    workout: { cap: "showcase.capWorkout", alt: "showcase.altWorkout" },
    session: { cap: "showcase.capSession", alt: "showcase.altSession" },
    catalog: { cap: "showcase.capCatalog", alt: "showcase.altCatalog" },
    history: { cap: "showcase.capHistory", alt: "showcase.altHistory" },
  };

  /* Bottom-sheet menu entries: one data-driven record per landing section. */
  const SECTION_ITEMS = [
    { id: "guide", href: "#guide", icon: "✨", labelKey: "nav.features", descKey: "menu.featuresDesc" },
    { id: "safety-demo", href: "#safety-demo", icon: "🛡️", labelKey: "nav.safety", descKey: "menu.safetyDesc" },
    { id: "gallery", href: "#gallery", icon: "📖", labelKey: "nav.gallery", descKey: "menu.galleryDesc" },
    { id: "install", href: "#install", icon: "📱", labelKey: "nav.install", descKey: "menu.installDesc" },
  ];

  function normalizeLang(value) {
    if (typeof value !== "string") return null;
    const lower = value.trim().toLowerCase();
    if (lower === "uk" || lower.startsWith("uk-")) return "uk";
    if (lower === "en" || lower.startsWith("en-")) return "en";
    return null;
  }

  function resolveLanguage(options) {
    const opts = options || {};
    const stored = SUPPORTED.indexOf(opts.stored) !== -1 ? opts.stored : null;
    if (stored) return stored;
    const rawList = Array.isArray(opts.languages)
      ? opts.languages
      : (typeof opts.languages === "string" ? [opts.languages] : []);
    for (let i = 0; i < rawList.length; i += 1) {
      const code = normalizeLang(rawList[i]);
      if (code === "uk") return "uk";
      if (code === "en") return "en";
    }
    const single = normalizeLang(opts.language);
    if (single) return single;
    return DEFAULT_LANGUAGE;
  }

  function resolveInitialLang(options) {
    return resolveLanguage(options);
  }

  function readStoredLanguage(storage) {
    if (!storage || typeof storage.getItem !== "function") return null;
    try {
      const raw = storage.getItem(STORAGE_KEY);
      return SUPPORTED.indexOf(raw) !== -1 ? raw : null;
    } catch (err) {
      return null;
    }
  }

  function storeLanguage(storage, lang) {
    if (SUPPORTED.indexOf(lang) === -1) {
      throw new Error(`Unsupported site language: ${lang}`);
    }
    if (!storage || typeof storage.setItem !== "function") return false;
    try {
      storage.setItem(STORAGE_KEY, lang);
      return lang;
    } catch (err) {
      return false;
    }
  }

  function appHref(lang) {
    const safe = SUPPORTED.indexOf(lang) !== -1 ? lang : DEFAULT_LANGUAGE;
    return `./app/?lang=${safe}`;
  }

  function translate(lang, key, vars) {
    const dict = STRINGS[lang] || STRINGS[DEFAULT_LANGUAGE];
    if (!Object.prototype.hasOwnProperty.call(dict, key)) {
      throw new Error(`Unknown site translation key: ${key}`);
    }
    let text = dict[key];
    if (vars) {
      Object.keys(vars).forEach((name) => {
        text = text.replace(new RegExp(`\\{${name}\\}`, "g"), String(vars[name]));
      });
    }
    return text;
  }

  function t(lang, key, vars) {
    return translate(lang, key, vars);
  }

  let currentLang = DEFAULT_LANG;
  let activeScreen = "workout";
  let activePlatform = "iphone";
  const activeZones = new Set();
  const flippedCards = new Set();
  let copyResetTimer = null;
  let activeSectionId = "";
  let sheetRuntime = null;

  function renderSheetItems(doc) {
    const list = doc.getElementById("site-sheet-items");
    if (!list) return;
    list.replaceChildren();
    SECTION_ITEMS.forEach((item) => {
      const btn = doc.createElement("button");
      btn.type = "button";
      btn.className = "site-sheet__item";
      btn.setAttribute("data-section", item.id);
      btn.setAttribute("data-href", item.href);

      const icon = doc.createElement("span");
      icon.className = "site-sheet__icon";
      icon.setAttribute("aria-hidden", "true");
      icon.textContent = item.icon;

      const text = doc.createElement("span");
      text.className = "site-sheet__text";

      const label = doc.createElement("span");
      label.className = "site-sheet__label";
      label.textContent = t(currentLang, item.labelKey);

      const desc = doc.createElement("span");
      desc.className = "site-sheet__desc";
      desc.textContent = t(currentLang, item.descKey);

      text.appendChild(label);
      text.appendChild(desc);
      btn.appendChild(icon);
      btn.appendChild(text);

      const isActive = activeSectionId === item.id;
      btn.classList.toggle("is-active", isActive);
      if (isActive) btn.setAttribute("aria-current", "location");

      btn.addEventListener("click", () => {
        if (sheetRuntime) sheetRuntime.navigate(item.id);
      });
      list.appendChild(btn);
    });
  }

  function setSheetOpen(doc, win, open) {
    const next = Boolean(open);
    const trigger = doc.getElementById("site-menu-btn");
    const sheet = doc.getElementById("site-sheet");
    const scrim = doc.getElementById("site-sheet-scrim");
    const body = doc.body;
    if (sheet) {
      sheet.classList.toggle("is-closed", !next);
      sheet.setAttribute("aria-hidden", next ? "false" : "true");
    }
    if (scrim) scrim.classList.toggle("is-closed", !next);
    if (trigger) trigger.setAttribute("aria-expanded", next ? "true" : "false");
    if (body) body.classList.toggle("is-sheet-open", next);
    if (next) {
      const closeBtn = doc.getElementById("site-sheet-close");
      const target = closeBtn || sheet;
      if (target && typeof target.focus === "function") target.focus();
    } else if (trigger && typeof trigger.focus === "function") {
      trigger.focus();
    }
    return next;
  }

  function scrollToSection(doc, win, id) {
    const target = doc.getElementById(id);
    if (!target) return false;
    const header = typeof doc.querySelector === "function" ? doc.querySelector(".site-header") : null;
    let headerHeight = 0;
    if (header && typeof header.getBoundingClientRect === "function") {
      headerHeight = header.getBoundingClientRect().height || 0;
    }
    if (
      win &&
      typeof win.scrollTo === "function" &&
      typeof target.getBoundingClientRect === "function"
    ) {
      const top = target.getBoundingClientRect().top + (win.pageYOffset || 0) - headerHeight - 8;
      win.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
      return true;
    }
    if (typeof target.scrollIntoView === "function") {
      target.scrollIntoView({ behavior: "smooth", block: "start" });
      return true;
    }
    return false;
  }

  function renderShowcase(doc) {
    const img = doc.getElementById("showcase-img");
    const cap = doc.getElementById("showcase-caption");
    const meta = SCREENS[activeScreen] || SCREENS.workout;
    const nextSrc = `./assets/screens/${currentLang}/${activeScreen}.png`;
    if (img) {
      if (img.getAttribute("src") !== nextSrc) {
        img.classList.add("is-fading");
        img.setAttribute("src", nextSrc);
        setTimeout(() => img.classList.remove("is-fading"), 160);
      }
      img.setAttribute("alt", t(currentLang, meta.alt));
    }
    if (cap) cap.textContent = t(currentLang, meta.cap);
    doc.querySelectorAll(".showcase-tab[data-screen]").forEach((btn) => {
      const isCurrent = btn.getAttribute("data-screen") === activeScreen;
      btn.classList.toggle("is-active", isCurrent);
      btn.setAttribute("aria-selected", isCurrent ? "true" : "false");
    });
  }

  function renderSafetyDemo(doc) {
    const grid = doc.getElementById("safety-cards");
    const status = doc.getElementById("safety-status");
    if (!grid) return;

    doc.querySelectorAll(".zone-pill[data-zone]").forEach((btn) => {
      const zone = btn.getAttribute("data-zone");
      const active = activeZones.has(zone);
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });

    const swappedCount = SAFETY_SLOTS.filter((slot) => activeZones.has(slot.zone)).length;
    if (status) {
      if (swappedCount === 0) {
        status.textContent = t(currentLang, "safety.statusNone");
        status.classList.remove("is-protecting");
      } else {
        const names = Array.from(activeZones).map((z) => t(currentLang, `safety.zone.${z}`)).join(", ");
        status.textContent = t(currentLang, "safety.statusActive", { zones: names, count: swappedCount });
        status.classList.add("is-protecting");
      }
    }

    grid.replaceChildren();
    SAFETY_SLOTS.forEach((slot) => {
      const isSafe = activeZones.has(slot.zone);
      const ex = isSafe ? slot.safe : slot.risky;
      const card = doc.createElement("article");
      card.className = "safety-card" + (isSafe ? " is-swapped" : "");

      const img = doc.createElement("img");
      img.className = "safety-card__thumb";
      img.src = `./assets/exercises/${encodeURIComponent(ex.id)}/0.webp`;
      img.alt = currentLang === "uk" ? ex.uk : ex.en;
      img.loading = "lazy";
      img.width = 92;
      img.height = 70;

      const body = doc.createElement("div");
      body.className = "safety-card__body";

      const tag = doc.createElement("span");
      tag.className = "safety-card__tag " + (isSafe ? "safety-card__tag--safe" : "safety-card__tag--risk");
      tag.textContent = isSafe
        ? t(currentLang, "safety.badgeSafe")
        : t(currentLang, "safety.badgeRisk", { zone: t(currentLang, `safety.zone.${slot.zone}`) });

      const name = doc.createElement("h3");
      name.className = "safety-card__name";
      name.textContent = currentLang === "uk" ? ex.uk : ex.en;

      const meta = doc.createElement("p");
      meta.className = "safety-card__meta";
      meta.textContent = currentLang === "uk" ? ex.metaUk : ex.metaEn;

      body.appendChild(tag);
      body.appendChild(name);
      body.appendChild(meta);
      card.appendChild(img);
      card.appendChild(body);
      grid.appendChild(card);
    });
  }

  function renderGallery(doc) {
    const track = doc.getElementById("gallery-track");
    if (!track) return;
    track.replaceChildren();

    GALLERY_EXERCISES.forEach((item) => {
      const flipped = flippedCards.has(item.id);
      const frame = flipped ? "1.webp" : "0.webp";
      const label = currentLang === "uk" ? item.uk : item.en;
      const badges = currentLang === "uk" ? item.badgesUk : item.badgesEn;

      const card = doc.createElement("article");
      card.className = "gallery-card";
      card.setAttribute("data-gallery-id", item.id);

      const media = doc.createElement("div");
      media.className = "gallery-card__media";
      media.setAttribute("role", "button");
      media.setAttribute("tabindex", "0");
      media.setAttribute("aria-label", `${label} — ${t(currentLang, "gallery.flip")}`);

      const img = doc.createElement("img");
      img.className = "gallery-card__img";
      img.src = `./assets/exercises/${encodeURIComponent(item.id)}/${frame}`;
      img.alt = label;
      img.loading = "lazy";
      img.width = 264;
      img.height = 198;

      const badge = doc.createElement("span");
      badge.className = "gallery-card__frame-badge";
      badge.textContent = t(currentLang, flipped ? "gallery.frameEnd" : "gallery.frameStart");

      media.appendChild(img);
      media.appendChild(badge);

      const body = doc.createElement("div");
      body.className = "gallery-card__body";

      const title = doc.createElement("h3");
      title.className = "gallery-card__name";
      title.textContent = label;

      const pills = doc.createElement("div");
      pills.className = "gallery-card__badges";
      badges.forEach((b) => {
        const sp = doc.createElement("span");
        sp.className = "meta-pill";
        sp.textContent = b;
        pills.appendChild(sp);
      });

      const flipBtn = doc.createElement("button");
      flipBtn.type = "button";
      flipBtn.className = "gallery-card__flip";
      flipBtn.textContent = t(currentLang, "gallery.flip");

      const doFlip = () => {
        if (flippedCards.has(item.id)) flippedCards.delete(item.id);
        else flippedCards.add(item.id);
        renderGallery(doc);
      };
      media.addEventListener("click", doFlip);
      media.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          doFlip();
        }
      });
      flipBtn.addEventListener("click", doFlip);

      body.appendChild(title);
      body.appendChild(pills);
      body.appendChild(flipBtn);
      card.appendChild(media);
      card.appendChild(body);
      track.appendChild(card);
    });
  }

  function renderPlatformSwitch(doc) {
    const iphonePanel = doc.getElementById("install-panel-iphone");
    const androidPanel = doc.getElementById("install-panel-android");
    if (iphonePanel) iphonePanel.hidden = activePlatform !== "iphone";
    if (androidPanel) androidPanel.hidden = activePlatform !== "android";
    doc.querySelectorAll(".platform-switch__btn[data-platform]").forEach((btn) => {
      const isCurrent = btn.getAttribute("data-platform") === activePlatform;
      btn.classList.toggle("is-active", isCurrent);
      btn.setAttribute("aria-selected", isCurrent ? "true" : "false");
    });
  }

  function renderAcronyms(doc, lang) {
    const spec = BRAND_ACRONYM[lang] || BRAND_ACRONYM[DEFAULT_LANGUAGE];
    doc.querySelectorAll("[data-brand-acronym]").forEach((el) => {
      el.replaceChildren();
      el.appendChild(doc.createTextNode(`${spec.prefix} — `));
      spec.words.forEach((word, index) => {
        if (index > 0) el.appendChild(doc.createTextNode(" · "));
        const strong = doc.createElement("strong");
        strong.textContent = word.slice(0, 1);
        el.appendChild(strong);
        el.appendChild(doc.createTextNode(word.slice(1)));
      });
    });
  }

  function applyLanguage(lang, doc) {
    const safe = SUPPORTED.indexOf(lang) !== -1 ? lang : DEFAULT_LANG;
    currentLang = safe;
    const root = doc.documentElement;
    if (root) root.lang = safe;

    doc.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (key) el.textContent = t(safe, key);
    });
    doc.querySelectorAll("[data-i18n-aria]").forEach((el) => {
      const key = el.getAttribute("data-i18n-aria");
      if (key) el.setAttribute("aria-label", t(safe, key));
    });
    doc.querySelectorAll("[data-i18n-content]").forEach((el) => {
      const key = el.getAttribute("data-i18n-content");
      if (key) el.setAttribute("content", t(safe, key));
    });
    doc.querySelectorAll(".js-open-app").forEach((link) => {
      link.setAttribute("href", appHref(safe));
    });
    doc.querySelectorAll(".lang-toggle__btn[data-lang]").forEach((btn) => {
      const isCurrent = btn.getAttribute("data-lang") === safe;
      btn.classList.toggle("is-active", isCurrent);
      btn.setAttribute("aria-pressed", isCurrent ? "true" : "false");
    });

    renderAcronyms(doc, safe);
    renderShowcase(doc);
    renderSafetyDemo(doc);
    renderGallery(doc);
    renderPlatformSwitch(doc);
    renderSheetItems(doc);
  }

  async function copyText(text, env) {
    const nav = env && env.navigator ? env.navigator : null;
    const doc = env && env.document ? env.document : null;
    if (nav && nav.clipboard && typeof nav.clipboard.writeText === "function") {
      await nav.clipboard.writeText(text);
      return true;
    }
    if (doc && typeof doc.execCommand === "function") {
      const ta = doc.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      doc.body.appendChild(ta);
      ta.select();
      let ok = false;
      try {
        ok = Boolean(doc.execCommand("copy"));
      } finally {
        doc.body.removeChild(ta);
      }
      if (ok) return true;
    }
    throw new Error("Clipboard unavailable");
  }

  async function copyDockerSnippet(doc, nav) {
    const code = doc.getElementById("docker-snippet");
    const btn = doc.getElementById("copy-docker");
    const feedback = doc.getElementById("copy-feedback");
    if (!code) return false;
    const text = code.textContent || "";
    let ok = false;
    try {
      ok = await copyText(text, { navigator: nav, document: doc });
    } catch (err) {
      ok = false;
    }

    if (feedback) {
      feedback.hidden = false;
      feedback.textContent = t(currentLang, ok ? "docker.copiedFeedback" : "docker.copyFailed");
    }
    if (btn && ok) {
      btn.textContent = t(currentLang, "docker.copied");
      if (copyResetTimer) clearTimeout(copyResetTimer);
      copyResetTimer = setTimeout(() => {
        btn.textContent = t(currentLang, "docker.copy");
      }, 2200);
    }
    return ok;
  }

  function initSite(doc, win) {
    const d = doc || (typeof document !== "undefined" ? document : null);
    const w = win || (typeof window !== "undefined" ? window : null);
    if (!d) return;

    let stored = null;
    try {
      if (w && w.localStorage) stored = w.localStorage.getItem(STORAGE_KEY);
    } catch (err) { /* storage unavailable */ }

    const nav = w && w.navigator ? w.navigator : {};
    const initial = resolveInitialLang({
      stored,
      languages: Array.isArray(nav.languages) ? nav.languages : [],
      language: typeof nav.language === "string" ? nav.language : "",
    });

    // Wire language buttons
    d.querySelectorAll(".lang-toggle__btn[data-lang]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const next = btn.getAttribute("data-lang");
        if (SUPPORTED.indexOf(next) === -1) return;
        try {
          if (w && w.localStorage) w.localStorage.setItem(STORAGE_KEY, next);
        } catch (err) { /* ignore */ }
        applyLanguage(next, d);
      });
    });

    // Wire bottom-sheet menu (trigger, close button, scrim, Escape, item navigation)
    const menuTrigger = d.getElementById("site-menu-btn");
    const sheetEl = d.getElementById("site-sheet");
    const sheetScrim = d.getElementById("site-sheet-scrim");
    const sheetClose = d.getElementById("site-sheet-close");
    function isSheetOpen() {
      return Boolean(sheetEl && !sheetEl.classList.contains("is-closed"));
    }
    if (menuTrigger) {
      menuTrigger.addEventListener("click", () => {
        setSheetOpen(d, w, !isSheetOpen());
      });
    }
    if (sheetClose) {
      sheetClose.addEventListener("click", () => setSheetOpen(d, w, false));
    }
    if (sheetScrim) {
      sheetScrim.addEventListener("click", () => setSheetOpen(d, w, false));
    }
    d.addEventListener("keydown", (event) => {
      if (!event || event.key !== "Escape") return;
      if (!isSheetOpen()) return;
      setSheetOpen(d, w, false);
    });

    // Wire interactive phone showcase tabs
    d.querySelectorAll(".showcase-tab[data-screen]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const screen = btn.getAttribute("data-screen");
        if (!Object.prototype.hasOwnProperty.call(SCREENS, screen)) return;
        activeScreen = screen;
        renderShowcase(d);
      });
    });

    // Wire interactive joint-safety zone pills
    d.querySelectorAll(".zone-pill[data-zone]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const zone = btn.getAttribute("data-zone");
        if (!zone) return;
        if (activeZones.has(zone)) activeZones.delete(zone);
        else activeZones.add(zone);
        renderSafetyDemo(d);
      });
    });

    // Wire gallery scroll arrows
    const track = d.getElementById("gallery-track");
    const prevBtn = d.getElementById("gallery-prev");
    const nextBtn = d.getElementById("gallery-next");
    if (track && prevBtn) {
      prevBtn.addEventListener("click", () => {
        if (typeof track.scrollBy === "function") track.scrollBy({ left: -290, behavior: "smooth" });
      });
    }
    if (track && nextBtn) {
      nextBtn.addEventListener("click", () => {
        if (typeof track.scrollBy === "function") track.scrollBy({ left: 290, behavior: "smooth" });
      });
    }

    // Wire iPhone / Android install switcher
    d.querySelectorAll(".platform-switch__btn[data-platform]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const platform = btn.getAttribute("data-platform");
        if (platform !== "iphone" && platform !== "android") return;
        activePlatform = platform;
        renderPlatformSwitch(d);
      });
    });

    // Wire Docker copy button
    const copyBtn = d.getElementById("copy-docker");
    if (copyBtn) {
      copyBtn.addEventListener("click", () => {
        copyDockerSnippet(d, nav);
      });
    }

    // Wire active state on top navigation links + bottom-sheet items (click + scrollspy)
    const navLinks = Array.from(d.querySelectorAll(".site-nav__link[href^='#']"));
    function setActiveNav(targetId) {
      activeSectionId = targetId || "";
      navLinks.forEach((link) => {
        const match = Boolean(targetId) && link.getAttribute("href") === `#${targetId}`;
        link.classList.toggle("is-active", match);
        if (match) link.setAttribute("aria-current", "location");
        else link.removeAttribute("aria-current");
      });
      d.querySelectorAll(".site-sheet__item[data-section]").forEach((btn) => {
        const match = Boolean(targetId) && btn.getAttribute("data-section") === targetId;
        btn.classList.toggle("is-active", match);
        if (match) btn.setAttribute("aria-current", "location");
        else btn.removeAttribute("aria-current");
      });
    }
    navLinks.forEach((link) => {
      link.addEventListener("click", () => {
        const href = link.getAttribute("href") || "";
        if (href.startsWith("#")) setActiveNav(href.slice(1));
      });
    });
    sheetRuntime = {
      doc: d,
      win: w,
      navigate(id) {
        setSheetOpen(d, w, false);
        setActiveNav(id);
        scrollToSection(d, w, id);
      },
    };
    if (SECTION_ITEMS.length && typeof w.IntersectionObserver === "function") {
      const observed = SECTION_ITEMS
        .map((item) => d.getElementById(item.id))
        .filter(Boolean);
      const visible = new Set();
      const observer = new w.IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) visible.add(entry.target.id);
            else visible.delete(entry.target.id);
          });
          const active = observed.find((sec) => visible.has(sec.id));
          setActiveNav(active ? active.id : "");
        },
        { rootMargin: "-25% 0px -55% 0px", threshold: 0.01 }
      );
      observed.forEach((sec) => observer.observe(sec));
    }

    // Default platform detection for install switcher (Android visitors see Android first)
    if (typeof nav.userAgent === "string" && /Android/i.test(nav.userAgent)) {
      activePlatform = "android";
    }

    applyLanguage(initial, d);
  }

  const GymSite = {
    STORAGE_KEY,
    SUPPORTED,
    DEFAULT_LANGUAGE,
    DEFAULT_LANG,
    BRAND_ACRONYM,
    DICTIONARIES: STRINGS,
    STRINGS,
    SAFETY_SLOTS,
    GALLERY_EXERCISES,
    SCREENS,
    SECTION_ITEMS,
    normalizeLang,
    resolveLanguage,
    resolveInitialLang,
    readStoredLanguage,
    storeLanguage,
    appHref,
    translate,
    t,
    copyText,
    renderAcronyms,
    renderSheetItems,
    setSheetOpen,
    scrollToSection,
    applyLanguage,
    copyDockerSnippet,
    initSite,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = GymSite;
  }
  if (global) {
    global.GymSite = GymSite;
  }
  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", () => initSite(document, window));
    } else {
      initSite(document, window);
    }
  }
})(typeof globalThis !== "undefined" ? globalThis : null);
