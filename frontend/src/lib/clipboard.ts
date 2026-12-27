export async function copyText(value: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(value);
  } catch {
    // navigator.clipboard needs a secure context. Tauri v2 serves from *.localhost,
    // which Chromium treats as trustworthy, so this should never be reached in either
    // `vite dev` or the packaged app — but the fallback costs a few lines and a
    // silently non-functional copy button would be worse.
    const textarea = document.createElement("textarea");
    textarea.value = value;
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    document.body.appendChild(textarea);
    textarea.select();
    document.execCommand("copy");
    document.body.removeChild(textarea);
  }
}
