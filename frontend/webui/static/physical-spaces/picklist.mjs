// Render only the current page. Release the PDF when the dialog closes.
import { getDocument, GlobalWorkerOptions } from '/static/pdfjs/pdf.min.mjs';
import '/static/pdfjs/erms-viewer.mjs';

GlobalWorkerOptions.workerSrc = '/static/pdfjs/pdf.worker.min.mjs';
const views = new Map();

export async function open(id, data) {
    const started = performance.now();
    const pdf = await getDocument({data: Uint8Array.from(atob(data), c => c.charCodeAt(0))}).promise;
    const host = document.getElementById(id);
    if (!host || !host.isConnected) {
        await pdf.destroy();
        return 0;
    }
    const state = {pdf, host, data, version: 0};
    views.set(id, state);
    const observer = new MutationObserver(() => {
        if (!host.isConnected) {
            observer.disconnect();
            views.delete(id);
            pdf.destroy();
        }
    });
    observer.observe(document.body, {childList: true, subtree: true});
    await show(id, 1);
    host.dataset.firstPageMs = (performance.now() - started).toFixed(2);
    return pdf.numPages;
}

export async function show(id, number) {
    const state = views.get(id);
    if (!state) return;
    const ticket = ++state.version;
    const page = await state.pdf.getPage(number);
    const viewport = page.getViewport({scale: 2});
    const canvas = document.createElement('canvas');
    canvas.width = Math.ceil(viewport.width);
    canvas.height = Math.ceil(viewport.height);
    canvas.style.width = '100%';
    canvas.style.display = 'block';
    await page.render({canvasContext: canvas.getContext('2d'), viewport}).promise;
    if (ticket === state.version) {
        state.host.replaceChildren(canvas);
        state.host.dataset.rendered = String(number);
    }
}

export function print(id) {
    const state = views.get(id);
    if (!state) return;
    window.__ermsPrintWindow = window.open('', '_blank');
    window.ermsPdfViewer.print(state.data);
}
