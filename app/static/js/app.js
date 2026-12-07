// Utilitaires globaux + composants Alpine.
// Build CSP d'Alpine : les attributs x-* ne contiennent que des noms de propriétés ou de méthodes ;
// toute logique vit ici, dans des composants nommés (Alpine.data). Pas de hx-on, pas de onclick.

document.addEventListener("alpine:init", () => {
  // Toast : window.dispatchEvent(new CustomEvent("toast", { detail: "Texte" })), ou HX-Trigger {"toast": "Texte"}.
  Alpine.data("toast", () => ({
    visible: false,
    message: "",
    timer: null,
    show(event) {
      this.message = event.detail?.value ?? event.detail;
      this.visible = true;
      clearTimeout(this.timer);
      this.timer = setTimeout(() => (this.visible = false), 4000);
    },
  }));

  // « Modifications enregistrées », en haut à droite, après chaque écriture (HX-Trigger: saved).
  Alpine.data("saved", () => ({
    visible: false,
    timer: null,
    show() {
      this.visible = true;
      clearTimeout(this.timer);
      this.timer = setTimeout(() => (this.visible = false), 1800);
    },
  }));

  // Aide du premier lancement d'un onglet : ouverte une fois, marquée vue côté serveur à la fermeture.
  Alpine.data("help", () => ({
    init() {
      this.$el.showModal();
      this.$el.addEventListener("close", () => htmx.ajax("POST", `/aide/${this.$el.dataset.tab}`, { swap: "none" }));
    },
    close() {
      this.$root.close();
    },
  }));

  // Liste déroulante qui envoie son formulaire dès qu'on change la valeur.
  Alpine.data("autoSubmit", () => ({
    submit() {
      this.$root.requestSubmit();
    },
  }));

  // Formulaire HTMX dont la cible est ailleurs : vidé après un envoi réussi.
  Alpine.data("resetOnSave", () => ({
    init() {
      this.$el.addEventListener("htmx:afterRequest", (e) => e.detail.successful && this.$el.reset());
    },
  }));

  // Formulaire de mission : le budget n'existe que pour une mission staffée ; le forfait est toujours au total.
  Alpine.data("missionForm", () => ({
    kind: "F",
    get staffed() {
      return this.kind === "F" || this.kind === "R";
    },
    get regie() {
      return this.kind === "R";
    },
  }));

  Alpine.data("printer", () => ({
    print() {
      window.print();
    },
  }));

  // Bouton Leia de l'en-tête : émet leia-open, que la barre latérale écoute.
  Alpine.data("leiaButton", () => ({
    open() {
      this.$dispatch("leia-open");
    },
  }));

  // Leia : barre latérale de discussion. L'historique vit dans la page (rien n'est stocké côté serveur).
  Alpine.data("leia", () => ({
    open: false,
    busy: false,
    draft: "",
    messages: [], // format Chat Completions, renvoyé tel quel au serveur à chaque tour
    pending: null, // écriture proposée par Leia, en attente de confirmation
    wrote: false,

    get visible() {
      return this.messages
        .filter((m) => (m.role === "user" || m.role === "assistant") && m.content)
        .map((m, i) => ({ key: i, text: m.content, cls: m.role === "user" ? "leia-msg is-user" : "leia-msg" }));
    },
    get empty() {
      return this.visible.length === 0;
    },
    get pendingText() {
      return this.pending?.summary ?? "";
    },
    show() {
      this.open = true;
      this.$nextTick(() => this.$refs.input.focus());
    },
    hide() {
      if (!this.open) return;
      this.open = false;
      if (this.wrote) location.reload(); // la page reflète ce que Leia a changé
    },
    keydown(e) {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        this.send();
      }
    },
    async send() {
      const text = this.draft.trim();
      if (!text || this.busy) return;
      this.draft = "";
      this.messages.push({ role: "user", content: text });
      await this.call("/api/leia", { messages: this.messages });
    },
    async confirm() {
      await this.call("/api/leia/confirmer", { messages: this.messages, pending: this.pending });
    },
    async refuse() {
      await this.call("/api/leia/refuser", { messages: this.messages, pending: this.pending });
    },
    async call(url, body) {
      this.busy = true;
      this.pending = null;
      try {
        const r = await fetch(url, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
        const data = await r.json();
        if (!r.ok) throw new Error(data.detail || "Leia ne répond pas.");
        this.messages = data.messages;
        this.pending = data.pending;
        this.wrote = this.wrote || data.wrote;
      } catch (err) {
        this.messages.push({ role: "assistant", content: err.message || "Leia ne répond pas." });
      } finally {
        this.busy = false;
        this.$nextTick(() => this.$refs.log.scrollTo({ top: this.$refs.log.scrollHeight }));
      }
    },
  }));
});

// Erreurs HTMX → toast (le serveur renvoie un texte court pour les requêtes HTMX en erreur).
const toast = (message) => window.dispatchEvent(new CustomEvent("toast", { detail: message }));
document.addEventListener("htmx:responseError", (e) => toast(e.detail.xhr.responseText || "Erreur"));
document.addEventListener("htmx:sendError", () => toast("Connexion impossible"));

// PWA : service worker (HTTPS ou localhost uniquement).
if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost")) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
