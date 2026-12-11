import { addEventListener, definePlugin, removeEventListener, toaster } from "@decky/api";
import {
  ButtonItem,
  ConfirmModal,
  DialogButton,
  Field,
  Focusable,
  PanelSection,
  PanelSectionRow,
  ProgressBar,
  ToggleField,
  showModal,
  staticClasses,
} from "@decky/ui";
import { useCallback, useEffect, useState } from "react";
import manifest from "@decky/manifest";
import { version } from "../package.json";
import {
  ComponentKey,
  ComponentState,
  Progress,
  State,
  cancelInstall,
  checkUpdates,
  getState,
  install,
  removeOldVersions,
  setAllowPrerelease,
} from "./backend";

const CHECK_INTERVAL_MS = 10 * 60 * 1000;
let lastCheck = 0;

const ORDER: ComponentKey[] = ["proton", "turnip", "lepton14"];
const LABELS: Record<ComponentKey, string> = {
  proton: "DroidDeck Proton",
  turnip: "DroidDeck Turnip",
  lepton14: "Lepton 14 (Armada)",
};
// tools Steam only picks up after a restart, and what the restart prompt says
const RESTART_HINT: Partial<Record<ComponentKey, string>> = {
  proton: "Steam needs to restart before it shows up in the compatibility tool list.",
  lepton14: "Steam needs to restart before it shows up. Then set an APK's compatibility tool to Lepton 14 (Armada).",
};

const mb = (bytes: number) => `${(bytes / 1048576).toFixed(0)} MB`;

// @decky/ui's SteamClient typings never import their own URL interface, so it resolves to the DOM's URL
const executeSteamURL = (url: string) =>
  (SteamClient.URL as unknown as { ExecuteSteamURL(url: string): void }).ExecuteSteamURL(url);

// Steam only reads compatibilitytools.d at startup
function promptSteamRestart(title: string, reason: string) {
  showModal(
    <ConfirmModal
      strTitle={title}
      strDescription={`${reason} Restarting closes any running game.`}
      strOKButtonText="Restart Steam"
      strCancelButtonText="Later"
      onOK={() => SteamClient.User.StartRestart(false)}
    />,
  );
}

const STAGE_TEXT: Record<Progress["stage"], string> = {
  downloading: "Downloading",
  verifying: "Verifying checksum",
  installing: "Extracting and installing",
  done: "Done",
  cancelled: "Cancelled",
  error: "Failed",
};

const indent = { paddingLeft: "12px", marginBottom: "8px" };
// fixed width so every row's name button ends at the same place
const actionButton = { width: "108px", minWidth: 0, flex: "0 0 auto", padding: "6px 8px" };

// One row per component: the name opens its settings, the button beside it does the main action
function ComponentRow({
  state,
  progress,
  expanded,
  onToggle,
  onState,
}: {
  state: ComponentState;
  progress: Progress | null;
  expanded: boolean;
  onToggle: () => void;
  onState: (s: State) => void;
}) {
  const { latest, prerequisite } = state;
  const old = state.installed.slice(1);
  const active = state.busy && progress && !["done", "cancelled", "error"].includes(progress.stage);
  const needsPrerequisite = prerequisite && !prerequisite.installed;

  let action = "Install";
  if (latest && state.latest_installed) action = "Reinstall";
  else if (latest && state.current) action = "Update";
  const pending = state.update_available && !state.latest_installed;

  let status = state.current ?? "Not installed";
  if (pending && latest) status += ` → ${latest.version}${latest.prerelease ? " (pre)" : ""}`;
  if (state.error) status = `⚠ ${state.error}`;
  else if (needsPrerequisite) status += ` · needs ${prerequisite.label}`;

  return (
    <>
      <PanelSectionRow>
        <Focusable style={{ display: "flex", gap: "6px", margin: "6px 0" }} flow-children="horizontal">
          <DialogButton
            style={{ flex: 1, minWidth: 0, padding: "6px 10px", textAlign: "left" }}
            onClick={onToggle}
          >
            <div style={{ fontSize: "14px", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
              {`${expanded ? "▾" : "▸"} ${state.label}`}
            </div>
            <div style={{ fontSize: "11px", opacity: 0.7, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
              {status}
            </div>
          </DialogButton>
          {active ? (
            <DialogButton
              style={actionButton}
              disabled={progress!.stage !== "downloading"}
              onClick={async () => onState(await cancelInstall(state.key))}
            >
              Cancel
            </DialogButton>
          ) : (
            <DialogButton
              style={actionButton}
              disabled={!latest || state.busy}
              onClick={async () => onState(await install(state.key))}
            >
              {pending ? `${action} ●` : action}
            </DialogButton>
          )}
        </Focusable>
      </PanelSectionRow>
      {active && (
        <PanelSectionRow>
          <div style={{ width: "100%" }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: "11px", marginBottom: "2px" }}>
              <span>{STAGE_TEXT[progress!.stage]}</span>
              {progress!.stage === "downloading" && progress!.total ? (
                <span>{`${mb(progress!.done)} / ${mb(progress!.total)}`}</span>
              ) : null}
            </div>
            <ProgressBar
              indeterminate={progress!.stage !== "downloading" || !progress!.total}
              nProgress={progress!.total ? (progress!.done / progress!.total) * 100 : 0}
            />
          </div>
        </PanelSectionRow>
      )}
      {expanded && (
        <div style={indent}>
          <PanelSectionRow>
            <Field label="Latest" bottomSeparator="none" description={latest?.size ? `Download size ${mb(latest.size)}` : undefined}>
              {latest ? `${latest.version}${latest.prerelease ? " (pre-release)" : ""}` : "Unknown"}
            </Field>
          </PanelSectionRow>
          <PanelSectionRow>
            <ToggleField
              label="Allow pre-releases"
              bottomSeparator="none"
              checked={state.allow_prerelease}
              disabled={state.busy}
              onChange={async (value) => onState(await setAllowPrerelease(state.key, value))}
            />
          </PanelSectionRow>
          {needsPrerequisite && (
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                bottomSeparator="none"
                description={`${state.label} runs on it.`}
                onClick={() => executeSteamURL(prerequisite.url)}
              >
                {`Install ${prerequisite.label}`}
              </ButtonItem>
            </PanelSectionRow>
          )}
          {state.key === "proton" && old.length > 0 && (
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                bottomSeparator="none"
                disabled={state.busy}
                description={`Keeps ${state.current}, removes ${old.map((i) => i.version).join(", ")}`}
                onClick={() =>
                  showModal(
                    <ConfirmModal
                      strTitle="Remove old Proton versions?"
                      strDescription={
                        `This deletes ${old.map((i) => i.name).join(", ")}. ` +
                        "Games set to one of these will need a different compatibility tool."
                      }
                      strOKButtonText="Remove"
                      bDestructiveWarning
                      onOK={async () => {
                        const next = await removeOldVersions(state.key);
                        onState(next);
                        if (next[state.key].installed.length < state.installed.length) {
                          promptSteamRestart(
                            "Old Proton versions removed",
                            "Steam needs to restart to drop them from the compatibility tool list.",
                          );
                        }
                      }}
                    />,
                  )
                }
              >
                {`Remove old versions (${old.length})`}
              </ButtonItem>
            </PanelSectionRow>
          )}
        </div>
      )}
    </>
  );
}

function Content() {
  const [state, setState] = useState<State | null>(null);
  const [progress, setProgress] = useState<Partial<Record<ComponentKey, Progress>>>({});
  const [checking, setChecking] = useState(false);
  const [expanded, setExpanded] = useState<ComponentKey | null>(null);

  const applyState = useCallback((s: State) => {
    setState(s);
    setProgress((prev) => {
      const next = { ...prev };
      for (const key of Object.keys(s) as ComponentKey[]) {
        if (s[key].progress) next[key] = s[key].progress!;
      }
      return next;
    });
  }, []);

  const runCheck = useCallback(async () => {
    setChecking(true);
    try {
      applyState(await checkUpdates());
      lastCheck = Date.now();
    } finally {
      setChecking(false);
    }
  }, [applyState]);

  useEffect(() => {
    getState().then(applyState).catch(() => {});
    if (Date.now() - lastCheck > CHECK_INTERVAL_MS) runCheck().catch(() => {});

    const onProgress = addEventListener<[ComponentKey, Progress]>("dd_progress", (key, p) =>
      setProgress((prev) => ({ ...prev, [key]: p })),
    );
    const onChanged = addEventListener<[ComponentKey]>("dd_state_changed", () => {
      getState().then(applyState).catch(() => {});
    });
    return () => {
      removeEventListener("dd_progress", onProgress);
      removeEventListener("dd_state_changed", onChanged);
    };
  }, [applyState, runCheck]);

  if (!state) {
    return (
      <PanelSection>
        <PanelSectionRow>Loading…</PanelSectionRow>
      </PanelSection>
    );
  }

  return (
    <>
      <PanelSection>
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={checking} onClick={runCheck}>
            {checking ? "Checking…" : "Check for updates"}
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
      <PanelSection>
        {ORDER.map((key) => (
          <ComponentRow
            key={key}
            state={state[key]}
            progress={progress[key] ?? null}
            expanded={expanded === key}
            onToggle={() => setExpanded((current) => (current === key ? null : key))}
            onState={applyState}
          />
        ))}
      </PanelSection>
      <PanelSection>
        <div style={{ textAlign: "center", fontSize: "12px", opacity: 0.6 }}>{`${manifest.name} v${version}`}</div>
      </PanelSection>
    </>
  );
}

export default definePlugin(() => {
  // toasts and prompts live here so they still fire when the panel is closed mid-install
  const onProgress = addEventListener<[ComponentKey, Progress]>("dd_progress", (key, p) => {
    const label = LABELS[key];
    const hint = RESTART_HINT[key];
    if (p.stage === "done" && hint) {
      promptSteamRestart(`${label} installed`, hint);
    } else if (p.stage === "done") {
      toaster.toast({
        title: `${label} installed`,
        body: "Pick it under Drivers in Armada Control's Compatibility tab",
      });
    } else if (p.stage === "error") {
      toaster.toast({ title: `${label} install failed`, body: `Open ${manifest.name} for details` });
    }
  });

  const onUpdate = addEventListener<[ComponentKey, string]>("dd_update_available", (key, latest) => {
    const label = LABELS[key];
    toaster.toast({ title: `${label} ${latest} available`, body: `Open ${manifest.name} to install it` });
  });

  return {
    name: manifest.name,
    titleView: <div className={staticClasses.Title}>{manifest.name}</div>,
    content: <Content />,
    icon: (
      <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none"
        stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <rect x="2" y="11" width="20" height="10" rx="4" />
        <path d="M12 2v11" />
        <path d="m8.5 9.5 3.5 3.5 3.5-3.5" />
      </svg>
    ),
    onDismount() {
      removeEventListener("dd_progress", onProgress);
      removeEventListener("dd_update_available", onUpdate);
    },
  };
});
