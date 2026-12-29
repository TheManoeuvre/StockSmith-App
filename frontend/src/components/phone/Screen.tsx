import { DevEditionBanner } from "../common/DevEditionBanner";
import { SampleWorkspaceBanner } from "../onboarding/SampleWorkspace";

/** A phone screen: fixed header, scrolling body and, if given, a footer that stays in reach. */
export function Screen({
  header,
  footer,
  children,
}: {
  header: React.ReactNode;
  footer?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className="flex h-dvh flex-col bg-slate-50 text-slate-900">
      {__DEV_EDITION__ && <DevEditionBanner />}
      <SampleWorkspaceBanner />
      <header className="border-b border-slate-200 px-4 pb-3 pt-2">
        <div className="mx-auto max-w-2xl">{header}</div>
      </header>
      <main className="flex-1 overflow-y-auto px-4 py-4">
        <div className="mx-auto max-w-2xl pb-8">{children}</div>
      </main>
      {footer && (
        <footer className="border-t border-slate-200 bg-white px-4 pb-6 pt-3">
          <div className="mx-auto max-w-2xl">{footer}</div>
        </footer>
      )}
    </div>
  );
}
