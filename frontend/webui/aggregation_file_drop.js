export default {
  props: ["pageId", "uploadUrl", "enabled", "physical", "collection"],
  template: `<div v-show="dragging" class="record-component-drop-target">
    <div v-if="blocked || rejectedDrop"><slot name="blocked" /></div>
    <div v-else-if="collection || fileCount <= 1"><slot name="single" /></div>
    <div v-else><slot name="multiple" /></div>
  </div>`,
  data() {
    return { dragging: false, rejectedDrop: false, fileCount: 0, hideTimer: null, pendingFiles: null };
  },
  computed: {
    blocked() { return this.physical || !this.enabled; },
  },
  mounted() {
    document.addEventListener("dragenter", this.onDragOver, true);
    document.addEventListener("dragover", this.onDragOver, true);
    document.addEventListener("dragleave", this.onDragLeave);
    document.addEventListener("drop", this.onDrop, true);
    document.addEventListener("dragend", this.onDragEnd);
  },
  beforeUnmount() {
    document.removeEventListener("dragenter", this.onDragOver, true);
    document.removeEventListener("dragover", this.onDragOver, true);
    document.removeEventListener("dragleave", this.onDragLeave);
    document.removeEventListener("drop", this.onDrop, true);
    document.removeEventListener("dragend", this.onDragEnd);
    this.clear();
  },
  methods: {
    acceptsDrag(event) {
      if (!event.dataTransfer?.types.includes("Files")) return false;
      // Dialog uploaders own drops on their files area, including a draft
      // opened from an aggregation. Leave their native events untouched.
      if (event.target.closest(".q-dialog") || document.querySelector(".q-dialog[role=dialog]")) return false;
      return !this.collection || this.isOverPage(event.target);
    },
    isOverPage(element) { return getHtmlElement(this.pageId)?.contains(element); },
    dropMode(element, fileCount) {
      if (this.collection) return "single";
      if (fileCount === 1) {
        const typed = element.closest('[data-drop-mode="typed"]');
        return typed && this.$el.contains(typed) ? "typed" : "single";
      }
      const target = element.closest('[data-drop-mode="separate"], [data-drop-mode="combined"]');
      return target && this.$el.contains(target) ? target.dataset.dropMode : null;
    },
    hide() { clearTimeout(this.hideTimer); this.dragging = false; this.rejectedDrop = false; },
    showOverlay() {
      this.dragging = true;
      clearTimeout(this.hideTimer);
      // A prohibited cursor can suppress the native drop event. Leave enough
      // time to read the reason after the last dragover in that case too.
      this.hideTimer = setTimeout(this.hide, this.blocked ? 2500 : 900);
    },
    clear() { this.hide(); this.pendingFiles = null; },
    onDragOver(event) {
      if (!this.acceptsDrag(event)) return;
      event.preventDefault();
      if (!this.isOverPage(event.target) || this.pendingFiles) {
        event.dataTransfer.dropEffect = "none";
        this.hide();
        return;
      }
      event.stopPropagation();
      this.rejectedDrop = false;
      if (this.blocked) {
        event.dataTransfer.dropEffect = "none";
        this.showOverlay();
        return;
      }
      this.fileCount = Array.from(event.dataTransfer.items || []).filter(item => item.kind === "file").length;
      const mode = this.dropMode(event.target, this.fileCount || 1);
      event.dataTransfer.dropEffect = mode ? "copy" : "none";
      this.showOverlay();
    },
    onDragLeave(event) {
      if (this.rejectedDrop || this.isOverPage(event.relatedTarget)) return;
      if (this.blocked && !event.relatedTarget &&
          this.isOverPage(document.elementFromPoint(event.clientX, event.clientY))) return;
      this.hide();
    },
    onDragEnd() { if (!this.rejectedDrop) this.hide(); },
    onDrop(event) {
      if (!this.acceptsDrag(event)) return;
      event.preventDefault();
      this.hide();
      if (!this.isOverPage(event.target)) return;
      event.stopPropagation();
      if (this.blocked) {
        this.rejectedDrop = true;
        this.showOverlay();
        return;
      }
      if (this.pendingFiles) return;
      const files = Array.from(event.dataTransfer.files);
      if (!files.length) return;
      const mode = this.dropMode(event.target, files.length);
      if (!mode) return;
      this.pendingFiles = files;
      if (this.collection) {
        this.$emit("files-dropped", { files: files.map(({name, size, type}) => ({name, size, type})) });
        return;
      }
      this.$emit("files-dropped", { count: files.length, separate: mode !== "combined", chooseType: mode === "typed", filenames: files.map(file => file.name) });
    },
    async transfer(index, url) {
      const file = this.pendingFiles?.[index];
      if (!file) return false;
      const form = new FormData();
      form.append("file", file, file.name);
      try {
        const response = await fetch((window.path_prefix || "") + url, {method: "POST", body: form});
        return response.ok;
      } catch (_) { return false; }
    },
    async upload() {
      if (!this.pendingFiles) return;
      const form = new FormData();
      // Unique form fields preserve duplicate filenames and the complete drop
      // order through NiceGUI's multi-upload route (which uses form.values()).
      this.pendingFiles.forEach((file, index) => form.append(`file-${index}`, file, file.name));
      try {
        const response = await fetch((window.path_prefix || "") + this.uploadUrl, { method: "POST", body: form });
        if (!response.ok) throw new Error("Upload failed");
      } catch (_) {
        this.$emit("upload-failed");
      }
    },
  },
};
