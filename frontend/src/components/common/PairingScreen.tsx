/** Shown on a phone or tablet that has no working password. */
export function PairingScreen() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-slate-50 p-8 text-center text-slate-900">
      <h1 className="text-xl font-semibold">Connect to StockSmith</h1>
      <p className="max-w-sm text-sm text-slate-600">
        On your computer, open StockSmith and go to <strong>Settings › Connection</strong>. Then scan
        the code under <strong>Phone and tablet access</strong> with this device's camera.
      </p>
    </div>
  );
}
