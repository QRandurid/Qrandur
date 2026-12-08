(() => {
  const supported = new Set(["et", "en", "ru"]);
  const locales = { et: "et-EE", en: "en-IE", ru: "ru-RU" };
  const dictionaries = window.QRANDUR_TRANSLATIONS || {};
  const textSources = new WeakMap();
  const attributeSources = new WeakMap();
  const translatedAttributes = ["aria-label", "alt", "placeholder", "title", "data-desc", "content"];
  const normalize = (value) => value.replace(/\s+/g, " ").trim();
  let language = "et";
  try {
    const saved = localStorage.getItem("qrandur-language");
    if (supported.has(saved)) language = saved;
  } catch {
    // Language switching also works when browser storage is unavailable.
  }

  function t(source) {
    if (language === "et") return source;
    const translated = dictionaries[language]?.[normalize(source)];
    return typeof translated === "string" ? translated : source;
  }

  function excluded(element) {
    return !element || Boolean(element.closest('script, style, textarea, code, pre, [translate="no"], [contenteditable]'));
  }

  function translateText(node) {
    if (excluded(node.parentElement) || !normalize(node.nodeValue || "")) return;
    let record = textSources.get(node);
    if (!record || node.nodeValue !== record.rendered) {
      record = { source: node.nodeValue, rendered: node.nodeValue };
      textSources.set(node, record);
    }
    const source = normalize(record.source);
    const translated = t(source);
    const output = translated === source ? record.source
      : record.source.match(/^\s*/)[0] + translated + record.source.match(/\s*$/)[0];
    record.rendered = output;
    if (node.nodeValue !== output) node.nodeValue = output;
  }

  function translateAttribute(element, attribute) {
    if (excluded(element) || !element.hasAttribute(attribute)) return;
    if (attribute === "content" && !(element.tagName === "META" && element.name === "description")) return;
    const current = element.getAttribute(attribute);
    if (!current) return;
    let records = attributeSources.get(element);
    if (!records) {
      records = new Map();
      attributeSources.set(element, records);
    }
    let record = records.get(attribute);
    if (!record || current !== record.rendered) {
      record = { source: current, rendered: current };
      records.set(attribute, record);
    }
    record.rendered = t(record.source);
    if (current !== record.rendered) element.setAttribute(attribute, record.rendered);
  }

  function translateTree(root) {
    if (root.nodeType === Node.TEXT_NODE) return translateText(root);
    if (root.nodeType !== Node.ELEMENT_NODE || excluded(root)) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    let node = root;
    do {
      if (node.nodeType === Node.TEXT_NODE) translateText(node);
      else if (!excluded(node)) {
        for (const attribute of translatedAttributes) translateAttribute(node, attribute);
      }
    } while ((node = walker.nextNode()));
  }

  // Keep the original text for every node. This preserves DOM elements, event
  // listeners and typed form values, and also translates updates from the game
  // preview, price selector, mobile menu and email-order form.
  const observer = new MutationObserver((records) => {
    for (const record of records) {
      if (record.type === "characterData") translateText(record.target);
      else if (record.type === "attributes") translateAttribute(record.target, record.attributeName);
      else for (const node of record.addedNodes) translateTree(node);
    }
  });
  const observe = () => observer.observe(document.documentElement, {
    subtree: true, childList: true, characterData: true,
    attributes: true, attributeFilter: translatedAttributes,
  });

  function setLanguage(next, persist = true) {
    if (!supported.has(next)) return;
    language = next;
    if (persist) {
      try { localStorage.setItem("qrandur-language", next); } catch { /* Optional storage. */ }
    }
    observer.disconnect();
    document.documentElement.lang = language;
    translateTree(document.documentElement);
    for (const button of document.querySelectorAll("[data-language]")) {
      button.setAttribute("aria-pressed", String(button.dataset.language === language));
    }
    const switcher = document.querySelector(".languageSwitcher");
    if (switcher) switcher.hidden = false;
    const announcement = document.getElementById("languageAnnouncement");
    if (announcement && persist) {
      announcement.textContent = {
        et: "Keel on eesti.", en: "Language changed to English.", ru: "Выбран русский язык.",
      }[language];
    }
    observe();
    document.dispatchEvent(new CustomEvent("qrandur:language-change", {
      detail: { language, locale: locales[language] },
    }));
  }

  window.QRANDUR_I18N = {
    get language() { return language; },
    get locale() { return locales[language]; },
    t, setLanguage,
  };
  document.querySelectorAll("[data-language]").forEach((button) => {
    button.addEventListener("click", () => setLanguage(button.dataset.language));
  });
  setLanguage(language, false);
})();
