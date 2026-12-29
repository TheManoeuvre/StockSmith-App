import { useState } from "react";
import { copyText } from "../../lib/clipboard";
import { pairingUrlFor } from "../../lib/pairing";
import { getSettings } from "../../lib/tauri";

/** For pasting into the pairing screen of a home screen web app, which starts unconnected. */
export function CopyConnectionLink() {
  const [copied, setCopied] = useState(false);
  // Set only if the browser refused to copy, so it can be copied by hand.
  const [link, setLink] = useState<string>();

  const copy = async () => {
    const { sharedPassword } = await getSettings();
    if (!sharedPassword) return;
    const url = pairingUrlFor(window.location.origin, sharedPassword);
    const ok = await copyText(url);
    setCopied(ok);
    setLink(ok ? undefined : url);
  };

  return (
    <div className="mt-8 border-t border-slate-200 pt-4 text-sm text-slate-500">
      <button type="button" onClick={copy} className="font-semibold text-blue-700">
        {copied ? "Link copied ✓" : "Copy connection link"}
      </button>
      <p className="mt-1">
        For connecting StockSmith on your home screen. It contains your password, so don't share it.
      </p>
      {link && <p className="mt-2 select-all break-all font-mono text-slate-700">{link}</p>}
    </div>
  );
}
