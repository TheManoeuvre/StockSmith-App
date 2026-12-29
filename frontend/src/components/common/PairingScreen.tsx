import { useState } from "react";
import { pairWithLink, type PairResult } from "../../lib/needsPairing";

const ERRORS: Record<Exclude<PairResult, "paired">, string> = {
  "not-a-link": "That isn't a connection link. Copy the whole link and try again.",
  rejected: "That link no longer works. Get a new one from your computer.",
  unreachable: "Can't reach your computer. Check StockSmith is running and you're on the same Wi-Fi.",
};

/** Shown on a phone or tablet that has no working password. */
export function PairingScreen({ onPaired }: { onPaired: () => void }) {
  const [link, setLink] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  const connect = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    const result = await pairWithLink(link);
    if (result === "paired") return onPaired();
    setError(ERRORS[result]);
    setBusy(false);
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-slate-50 p-8 text-center text-slate-900">
      <h1 className="text-xl font-semibold">Connect to StockSmith</h1>
      <p className="max-w-sm text-sm text-slate-600">
        On your computer, open StockSmith and go to <strong>Settings › Connection</strong>. Then scan
        the code under <strong>Phone and tablet access</strong> with this device's camera.
      </p>
      <form onSubmit={connect} className="mt-6 flex w-full max-w-sm flex-col gap-2 border-t border-slate-200 pt-6">
        <label htmlFor="pairing-link" className="text-sm text-slate-600">
          Opened this from your home screen? Paste your connection link instead. To get it, open
          StockSmith in your browser and tap <strong>Copy connection link</strong> at the bottom.
        </label>
        <input
          id="pairing-link"
          value={link}
          onChange={(e) => setLink(e.target.value)}
          placeholder="Paste the link here"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-base"
        />
        <button
          type="submit"
          disabled={busy || !link.trim()}
          className="rounded-lg bg-blue-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50"
        >
          Connect
        </button>
        {error && (
          <p role="alert" className="text-sm text-red-700">
            {error}
          </p>
        )}
      </form>
    </div>
  );
}
