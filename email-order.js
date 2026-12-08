(() => {
  const form = document.getElementById("orderForm");
  const submit = document.getElementById("checkoutSubmit");
  const note = document.getElementById("formNote");
  const info = document.getElementById("emailOrderInfo");
  const actions = document.getElementById("emailOrderActions");
  const copy = document.getElementById("emailOrderCopy");
  const draftBox = document.getElementById("emailOrderDraft");
  const draftText = document.getElementById("emailOrderText");
  const openMail = document.getElementById("emailOrderOpenMail");
  const instructions = document.getElementById("orderInstructions");
  const recipient = "of.qrandur@gmail.com";
  const subject = "QRänduri kaartide tellimus";
  const t = (source) => window.QRANDUR_I18N?.t(source) || source;
  const money = (cents) => new Intl.NumberFormat(window.QRANDUR_I18N?.locale || "et-EE", {
    style: "currency", currency: "EUR",
  }).format(cents / 100);
  const reminder = "Kiri tuleb e-posti rakendusest ise ära saata. Vorm ei saada tellimust automaatselt.";
  let paymentStarted = false;

  function amountForQuantity() {
    const quantity = form.elements.namedItem("quantity").value;
    const card = [...document.querySelectorAll(".package[data-qty]")]
      .find((option) => option.dataset.qty === quantity);
    const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(card?.dataset.price || "");
    if (!match) return null;
    const cents = Number(match[1]) * 100 + Number((match[2] || "").padEnd(2, "0"));
    return Number.isSafeInteger(cents) && cents > 0 ? cents : null;
  }

  function clearDraft() {
    if (form.dataset.orderMode !== "email") return;
    draftBox.hidden = true;
    draftText.value = "";
    openMail.hidden = true;
    openMail.removeAttribute("href");
    note.textContent = reminder;
    const cents = amountForQuantity();
    submit.disabled = cents === null;
    if (cents !== null) {
      document.getElementById("orderPrice").textContent = money(cents);
    }
  }

  function setMode(mode) {
    if (mode === "payment-started") {
      paymentStarted = true;
      mode = "online";
    }
    if (mode === "email" && paymentStarted) return;
    if (!["email", "online", "loading"].includes(mode)) return;
    form.dataset.orderMode = mode;
    const email = mode === "email";
    form.closest(".orderBox").classList.toggle("is-email-order", email);
    info.hidden = !email;
    actions.hidden = !email;
    if (!email) {
      draftBox.hidden = true;
      openMail.hidden = true;
      instructions.textContent = "Vali kaartide kogus ja tarneviis, sisesta kontaktandmed ning vali makseviis. Enne maksmist saad makselehel tellimuse üle vaadata.";
      submit.disabled = true;
      submit.textContent = mode === "loading" ? "Laadin tellimise valikuid…" : "Edasi maksma";
      return;
    }
    for (const id of ["paymentMethods", "deliveryMethods"]) {
      const fieldset = document.getElementById(id);
      if (fieldset) fieldset.disabled = true;
    }
    instructions.textContent = "Vali kaartide kogus ja sisesta kontaktandmed. Tellimuse saad saata e-postiga; tarne ja maksmise lepime kokku kirjavahetuses.";
    submit.textContent = "Koosta tellimus e-postiga";
    clearDraft();
  }

  function createDraft() {
    if (form.dataset.orderMode !== "email" || paymentStarted) return null;
    const name = form.elements.namedItem("name");
    name.setCustomValidity(name.value.trim() ? "" : t("Sisesta oma nimi."));
    if (!form.reportValidity()) return null;
    const cents = amountForQuantity();
    if (cents === null) return null;
    const value = (key) => form.elements.namedItem(key).value.trim();
    const quantity = value("quantity");
    const body = [
      t("Tere!"), "", t("Soovin tellida QRänduri kaarte."), "",
      `${t("Kogus")}: ${quantity} ${t(quantity === "1" ? "kaart" : "kaarti")}`,
      `${t("Kaartide hind")}: ${money(cents)}`,
      t("Tarneviisi, tarnehinna ja maksmise lepime kokku e-posti teel."), "",
      `${t("Nimi")}: ${value("name")}`, `${t("E-post")}: ${value("email")}`,
      `${t("Telefon")}: ${value("phone") || t("Ei ole lisatud")}`, "",
      `${t("Lisainfo")}:`, value("message") || t("Ei ole lisatud"), "", t("Aitäh!"),
    ].join("\r\n");
    draftText.value = `${t("Saaja")}: ${recipient}\r\n${t("Teema")}: ${t(subject)}\r\n\r\n${body}`;
    draftBox.hidden = false;
    openMail.href = `mailto:${recipient}?subject=${encodeURIComponent(t(subject))}&body=${encodeURIComponent(body)}`;
    openMail.hidden = false;
    return body;
  }

  form.addEventListener("submit", (event) => {
    if (form.dataset.orderMode !== "email") return;
    event.preventDefault();
    if (!createDraft()) return;
    note.textContent = "E-kirja mustand on koostatud. Vaata kiri e-posti rakenduses üle ja saada see ise ära. Kui rakendus ei avane, kopeeri allolev tekst oma e-kirja.";
    openMail.click();
  });

  copy.addEventListener("click", async () => {
    if (!createDraft()) return;
    const text = draftText.value;
    try {
      await navigator.clipboard.writeText(text);
      if (form.dataset.orderMode === "email" && draftText.value === text) {
        note.textContent = `Tellimuse tekst on kopeeritud. Kleebi see e-kirja ja saada aadressile ${recipient}.`;
      }
    } catch {
      if (form.dataset.orderMode === "email" && draftText.value === text) {
        note.textContent = "Automaatne kopeerimine ei õnnestunud. Märgi allolev tekst ja kopeeri see käsitsi oma e-kirja.";
        draftText.focus();
        draftText.select();
      }
    }
  });

  form.addEventListener("input", (event) => {
    if (event.target.name === "name") event.target.setCustomValidity("");
    if (event.target !== draftText) clearDraft();
  });
  form.addEventListener("change", clearDraft);
  document.addEventListener("qrandur:quantity-change", clearDraft);
  document.addEventListener("qrandur:checkout-mode", (event) => setMode(event.detail?.mode));
  document.addEventListener("qrandur:language-change", () => {
    if (form.dataset.orderMode !== "email") return;
    if (!draftBox.hidden) createDraft();
    const cents = amountForQuantity();
    if (cents !== null) document.getElementById("orderPrice").textContent = money(cents);
    const name = form.elements.namedItem("name");
    if (name.validity.customError) name.setCustomValidity(name.value.trim() ? "" : t("Sisesta oma nimi."));
  });
  // Default to the usable email flow even if the optional checkout service fails to load.
  setMode("email");
})();
