import { DialogButton, Focusable, NavEntryPositionPreferences, PanelSectionRow, ProgressBar } from "@decky/ui";
import { Progress } from "./backend";

export const mb = (bytes: number) => `${(bytes / 1048576).toFixed(0)} MB`;

export const STAGE_TEXT: Record<Progress["stage"], string> = {
  connecting: "Connecting",
  downloading: "Downloading",
  verifying: "Verifying checksum",
  installing: "Extracting and installing",
  done: "Done",
  cancelled: "Cancelled",
  error: "Failed",
};

export const indent = { paddingLeft: "12px", marginBottom: "8px" };
// fixed width so every row's name button ends at the same place
const actionButton = { width: "108px", minWidth: 0, flex: "0 0 auto", padding: "6px 8px" };
const ellipsis = { whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" } as const;

// only the stage counts: a state's `busy` comes with the reply to the button press, after the first progress
export const isActive = (progress: Progress | null) =>
  !!progress && !["done", "cancelled", "error"].includes(progress.stage);

/**
 * The name opens the row's settings (inline when `expanded` is given, otherwise in a popup); the button beside it
 * does the main action, or cancels a download.
 */
export function RowHeader({
  label,
  status,
  expanded,
  onToggle,
  progress,
  active,
  onCancel,
  action,
  actionDisabled,
  onAction,
}: {
  label: string;
  status: string;
  expanded?: boolean;
  onToggle: () => void;
  progress: Progress | null;
  active: boolean;
  onCancel: () => void;
  action: string;
  actionDisabled: boolean;
  onAction: () => void;
}) {
  return (
    <PanelSectionRow>
      {/* without MAINTAIN_X, up and down go to whichever of the two was last focused in each row */}
      <Focusable
        style={{ display: "flex", gap: "6px", margin: "6px 0" }}
        flow-children="row"
        navEntryPreferPosition={NavEntryPositionPreferences.MAINTAIN_X}
      >
        <DialogButton style={{ flex: 1, minWidth: 0, padding: "6px 10px", textAlign: "left" }} onClick={onToggle}>
          <div style={{ fontSize: "14px", ...ellipsis }}>{expanded === undefined ? label : `${expanded ? "▾" : "▸"} ${label}`}</div>
          <div style={{ fontSize: "11px", opacity: 0.7, ...ellipsis }}>{status}</div>
        </DialogButton>
        {active ? (
          <DialogButton style={actionButton} disabled={progress!.stage !== "downloading"} onClick={onCancel}>
            Cancel
          </DialogButton>
        ) : (
          <DialogButton style={actionButton} disabled={actionDisabled} onClick={onAction}>
            {action}
          </DialogButton>
        )}
      </Focusable>
    </PanelSectionRow>
  );
}

export function ProgressRow({ progress, installing }: { progress: Progress; installing?: string }) {
  return (
    <PanelSectionRow>
      <div style={{ width: "100%" }}>
        <div style={{ display: "flex", justifyContent: "space-between", fontSize: "11px", marginBottom: "2px" }}>
          <span>{(progress.stage === "installing" && installing) || STAGE_TEXT[progress.stage]}</span>
          {progress.stage === "downloading" && progress.total ? (
            <span>{`${mb(progress.done)} / ${mb(progress.total)}`}</span>
          ) : null}
        </div>
        <ProgressBar
          indeterminate={progress.stage !== "downloading" || !progress.total}
          nProgress={progress.total ? (progress.done / progress.total) * 100 : 0}
        />
      </div>
    </PanelSectionRow>
  );
}
