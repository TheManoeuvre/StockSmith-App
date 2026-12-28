import { Link } from "@tanstack/react-router";

/** A phone left on a take that has since been approved on the computer. */
export function PhoneTakeClosed() {
  return (
    <div role="dialog" aria-modal="true" aria-label="Stock take finished" className="fixed inset-0 z-40 flex flex-col items-center justify-center gap-4 bg-white p-8 text-center">
      <p className="text-lg font-semibold">This stock take is finished.</p>
      <Link to="/" className="rounded-lg bg-slate-900 px-5 py-3 text-white">
        Back to home
      </Link>
    </div>
  );
}
