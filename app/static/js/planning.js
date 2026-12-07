// Planning : sélection d'une plage de demi-journées sur une ligne (souris, doigt ou clavier),
// puis menu au-dessus de la sélection. Le choix part au serveur, qui renvoie tout le bloc #planning.

document.addEventListener("alpine:init", () => {
  Alpine.data("planner", () => ({
    open: false,
    row: null,
    anchor: null,
    end: null,
    dragging: false,

    get isWork() { return this.row === "work"; },
    get isStaffing() { return this.row === "staffing"; },
    get isPresence() { return this.row === "presence"; },

    rowCells() {
      return [...this.$root.querySelectorAll(`.cell[data-row="${this.row}"]`)];
    },
    selected() {
      const [a, b] = [Math.min(this.anchor, this.end), Math.max(this.anchor, this.end)];
      return this.rowCells().filter((c) => !c.disabled && +c.dataset.index >= a && +c.dataset.index <= b);
    },
    // Un seul cadre autour de la sélection ; il glisse d'une case à l'autre (transition CSS).
    paint() {
      const frame = this.$refs.selection;
      const cells = this.row === null ? [] : this.selected();
      cells.forEach((c) => c.setAttribute("aria-pressed", "true"));
      this.rowCells().filter((c) => !cells.includes(c)).forEach((c) => c.removeAttribute("aria-pressed"));
      if (!cells.length) {
        frame.hidden = true;
        frame.classList.remove("is-live");
        return;
      }
      const grid = this.$refs.week.getBoundingClientRect();
      const first = cells[0].getBoundingClientRect();
      const last = cells[cells.length - 1].getBoundingClientRect();
      frame.style.transform = `translate(${first.left - grid.left}px, ${first.top - grid.top}px)`;
      frame.style.width = `${last.right - first.left}px`;
      frame.style.height = `${first.height}px`;
      if (frame.hidden) {
        frame.hidden = false; // première case : apparaît en place, sans glisser depuis l'ancienne position
        frame.getBoundingClientRect();
        frame.classList.add("is-live");
      }
    },
    start(cell, extend) {
      if (extend && this.row === cell.dataset.row && this.anchor !== null) {
        this.end = +cell.dataset.index;
      } else {
        this.row = cell.dataset.row;
        this.anchor = this.end = +cell.dataset.index;
      }
      this.open = false;
      this.paint();
    },

    press(e) {
      if (e.button !== 0) return;
      e.preventDefault(); // pas de sélection de texte pendant le glisser
      const cell = e.currentTarget;
      // Au doigt, le navigateur capture le pointeur : on le relâche pour recevoir pointerenter des voisines.
      if (cell.hasPointerCapture(e.pointerId)) cell.releasePointerCapture(e.pointerId);
      this.start(cell, e.shiftKey);
      this.dragging = true;
      window.addEventListener("pointerup", () => this.release(), { once: true });
    },
    extend(e) {
      const cell = e.currentTarget;
      if (!this.dragging || cell.dataset.row !== this.row) return;
      this.end = +cell.dataset.index;
      this.paint();
    },
    release() {
      this.dragging = false;
      if (this.row !== null) this.openMenu();
    },
    key(e) {
      this.start(e.currentTarget, e.shiftKey);
      this.openMenu();
    },

    openMenu() {
      if (!this.selected().length) return this.cancel();
      this.open = true;
      this.$nextTick(() => this.place());
    },
    place() {
      const cells = this.selected();
      const menu = this.$refs.menu;
      const box = this.$root.getBoundingClientRect();
      const first = cells[0].getBoundingClientRect();
      const last = cells[cells.length - 1].getBoundingClientRect();
      const header = document.querySelector(".topbar").getBoundingClientRect().bottom;
      let top = first.top - box.top - menu.offsetHeight - 8; // au-dessus de la sélection
      if (first.top - menu.offsetHeight - 8 < header) top = last.bottom - box.top + 8; // sinon en dessous
      const left = Math.min(Math.max(first.left - box.left, 0), box.width - menu.offsetWidth);
      menu.style.top = `${top}px`;
      menu.style.left = `${left}px`;
      [...menu.querySelectorAll("button")].find((b) => b.offsetParent)?.focus({ preventScroll: true });
    },

    choose(e) {
      const cells = this.selected().map((c) => c.dataset.cell).join(",");
      const values = { row: this.row, cells, value: e.currentTarget.dataset.value, semaine: this.$root.dataset.week };
      this.open = false;
      htmx.ajax("POST", this.$root.dataset.url, { values, target: "#planning", swap: "outerHTML" });
    },
    cancel(e) {
      // Le clic qui termine une sélection tombe sur une case : ce n'est pas un clic « à côté » du menu.
      if (e?.target?.closest?.(".cell") && e.type === "click") return;
      this.open = false;
      this.row = null;
      this.paint();
    },
  }));
});
