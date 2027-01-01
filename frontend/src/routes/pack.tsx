import { createFileRoute, Navigate } from "@tanstack/react-router";

/** The phone's packing screen (PhoneShell renders it). On a computer, packing is part of Orders. */
export const Route = createFileRoute("/pack")({
  component: () => <Navigate to="/orders" replace />,
});
