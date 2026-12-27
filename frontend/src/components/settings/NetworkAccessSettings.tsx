import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import qrcode from "qrcode-generator";
import { useEffect, useState } from "react";
import { networkAccessApi } from "../../api/networkAccess";
import { pairingUrl } from "../../lib/pairing";
import { getSettings, isDesktopApp, isHostDevice, restartApp, saveSettings } from "../../lib/tauri";
import { ConfirmDialog } from "../common/ConfirmDialog";
import { ErrorBanner } from "../common/ErrorBanner";
import { Switch } from "../common/Switch";
import { HelpLink } from "../help/HelpLink";
import { SettingsCard } from "./SettingsCard";

/** Settings › Connection, on the PC only: let a phone or tablet on the same network connect. */
export function NetworkAccessSettings({ onPasswordChanged }: { onPasswordChanged?: () => void }) {
  const [isHost, setIsHost] = useState(false);
  useEffect(() => {
    if (isDesktopApp()) isHostDevice().then(setIsHost);
  }, []);
  return isHost ? <HostNetworkAccess onPasswordChanged={onPasswordChanged} /> : null;
}

function HostNetworkAccess({ onPasswordChanged }: { onPasswordChanged?: () => void }) {
  const queryClient = useQueryClient();
  const [confirmingReset, setConfirmingReset] = useState(false);

  const { data: access, error } = useQuery({
    queryKey: ["network-access"],
    queryFn: networkAccessApi.get,
  });
  const { data: settings } = useQuery({
    queryKey: ["settings", "connection"],
    queryFn: getSettings,
  });

  const toggle = useMutation({
    mutationFn: (enabled: boolean) => networkAccessApi.setEnabled(enabled),
    onSuccess: (updated) => queryClient.setQueryData(["network-access"], updated),
  });
  const restart = useMutation({ mutationFn: restartApp });
  const reset = useMutation({
    mutationFn: async () => {
      const { shared_password } = await networkAccessApi.resetPassword();
      // Straight away: the old password has already stopped working, including here.
      await saveSettings({ backendUrl: settings!.backendUrl!, sharedPassword: shared_password });
    },
    onSuccess: () => {
      setConfirmingReset(false);
      onPasswordChanged?.();
      return queryClient.invalidateQueries({ queryKey: ["settings", "connection"] });
    },
  });

  const address = access?.addresses[0];
  const link =
    access?.active && address && settings?.sharedPassword
      ? pairingUrl(address, access.port, settings.sharedPassword)
      : null;

  return (
    <SettingsCard
      title="Phone and tablet access"
      help="Use StockSmith in the browser on a phone or tablet connected to the same Wi-Fi as this computer."
    >
      <div className="flex items-start gap-2 text-sm">
        <Switch
          id="network-access-toggle"
          className="mt-0.5"
          checked={access?.enabled ?? false}
          disabled={!access?.can_change || toggle.isPending}
          onChange={(enabled) => toggle.mutate(enabled)}
        />
        <label htmlFor="network-access-toggle">
          <span className="font-medium">Allow access from my network</span>
          <span className="block text-slate-500">
            Only turn this on for a network you trust, such as your home Wi-Fi. The connection is not
            encrypted. <HelpLink doc="phone-and-tablet" />
          </span>
        </label>
      </div>

      {access && !access.can_change && (
        <p className="text-sm text-slate-500">This can only be changed in the installed desktop app.</p>
      )}

      {access && access.enabled !== access.active && (
        <div className="flex items-center gap-3 text-sm">
          <span className="text-amber-700">Restart StockSmith to apply this.</span>
          <button
            type="button"
            onClick={() => restart.mutate()}
            disabled={restart.isPending}
            className="rounded border border-slate-300 px-3 py-1.5 hover:bg-slate-50"
          >
            Restart now
          </button>
        </div>
      )}

      {access?.active && !address && (
        <p className="text-sm text-amber-700">
          No network address found. Check this computer is connected to your network, then reopen this page.
        </p>
      )}

      {link && (
        <div className="flex flex-wrap items-start gap-4 border-t border-slate-100 pt-3 text-sm">
          <QrCode value={link} />
          <div className="flex max-w-sm flex-col gap-2">
            <p>Scan this with your phone or tablet's camera, then open the link.</p>
            <p className="text-slate-500">
              Address: <span className="font-mono">{`http://${address}:${access!.port}`}</span>
              {access!.addresses.length > 1 && (
                <> (this computer also has {access!.addresses.slice(1).join(", ")})</>
              )}
            </p>
            <p className="text-slate-500">The code contains your password, so don't share a picture of it.</p>
          </div>
        </div>
      )}

      {access?.can_change && (
        <div className="border-t border-slate-100 pt-3">
          <button
            type="button"
            onClick={() => setConfirmingReset(true)}
            className="rounded border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50"
          >
            Disconnect all devices
          </button>
        </div>
      )}

      <ErrorBanner error={error ?? toggle.error ?? restart.error ?? reset.error} />

      <ConfirmDialog
        open={confirmingReset}
        title="Disconnect all devices?"
        body="This changes the password. Every phone and tablet has to scan the new code to get back in."
        confirmLabel="Disconnect"
        busy={reset.isPending}
        onConfirm={() => reset.mutate()}
        onCancel={() => setConfirmingReset(false)}
      />
    </SettingsCard>
  );
}

function QrCode({ value }: { value: string }) {
  const qr = qrcode(0, "M");
  qr.addData(value);
  qr.make();
  return (
    <img
      src={qr.createDataURL(5, 8)}
      alt="QR code for connecting a phone or tablet"
      className="h-48 w-48"
      style={{ imageRendering: "pixelated" }}
    />
  );
}
