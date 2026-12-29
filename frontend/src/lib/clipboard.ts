export async function copyText(value: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(value);
    return true;
  } catch {
    // navigator.clipboard needs a secure context. The desktop app has one; a phone or tablet
    // on plain http over the network doesn't, so it relies on this fallback.
    const textarea = document.createElement("textarea");
    textarea.value = value;
    textarea.readOnly = true; // keeps the keyboard from opening on a phone
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    document.body.appendChild(textarea);
    textarea.select();
    textarea.setSelectionRange(0, value.length); // iOS ignores select() on its own
    const copied = document.execCommand("copy");
    document.body.removeChild(textarea);
    return copied;
  }
}
