import { addEventListener, definePlugin, removeEventListener, toaster } from "@decky/api";
import {
  ButtonItem,
  ConfirmModal,
  DropdownItem,
  Field,
  PanelSection,
  PanelSectionRow,
  ToggleField,
  showModal,
  staticClasses,
} from "@decky/ui";
import { useCallback, useEffect, useState } from "react";
import manifest from "@decky/manifest";
import { version } from "../package.json";
import { AppsSection, addToSteam } from "./apps";
import {
  AppsState,
  ComponentKey,
  ComponentState,
  LeptonState,
  Progress,
  SelfState,
  ShortcutSpec,
  State,
  Wallpaper,
  WallpaperState,
  cancelInstall,
  checkUpdates,
  getSelfState,
  getAppsState,
  getGithubStatus,
  getState,
  install,
  installAll,
  installSelfUpdate,
  removeOldVersions,
  setAllowPrerelease,
  setLeptonWallpaper,
} from "./backend";
import { ProgressRow, RowHeader, indent, isActive, mb } from "./common";
import { restartQueue } from "./restart";
import { showUpdate } from "./notes";
import { downloadStage, downloadTestedLepton, onDownloadStage, renameLeptonTool } from "./lepton";

const CHECK_INTERVAL_MS = 10 * 60 * 1000;
let lastCheck = 0;

const ORDER: ComponentKey[] = ["proton", "turnip", "lepton14"];
const LABELS: Record<ComponentKey, string> = {
  proton: "DroidDeck Proton",
  turnip: "DroidDeck Turnip",
  lepton14: "Lepton 14 (DCL-Armada)",
};
// tools Steam only picks up after a restart, and what the restart prompt says
const RESTART_HINT: Partial<Record<ComponentKey, string>> = {
  proton: "Steam needs to restart before it shows up in the compatibility tool list.",
  lepton14: "Steam needs to restart before it shows up. Then set an APK's compatibility tool to Lepton 14 (DCL-Armada).",
};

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
  const active = isActive(progress);
  // a tool that names its tested Lepton 14 build offers to download that instead of Steam's current one
  const lepton = state.lepton && state.lepton.state !== "unmanaged" ? state.lepton : null;
  const needsPrerequisite = !lepton && prerequisite && !prerequisite.installed;

  let action = "Install";
  if (latest && state.latest_installed) action = "Reinstall";
  else if (latest && state.current) action = "Update";
  const pending = state.update_available && !state.latest_installed;

  let status = state.current ?? "Not installed";
  if (pending && latest) status += ` → ${latest.version}${latest.prerelease ? " (pre)" : ""}`;
  if (state.error) status = `⚠ ${state.error}`;
  else if (needsPrerequisite) status += ` · needs ${prerequisite.label}`;
  else if (lepton?.error) status += " · Lepton 14 download failed";
  else if (lepton?.state === "missing") status += " · needs Lepton 14";
  else if (lepton?.state === "untested") status += " · untested Lepton 14";

  return (
    <>
      <RowHeader
        label={state.label}
        status={status}
        expanded={expanded}
        onToggle={onToggle}
        progress={progress}
        active={active}
        onCancel={async () => onState(await cancelInstall(state.key))}
        action={pending ? `${action} ●` : action}
        actionDisabled={!latest || state.busy}
        onAction={async () => {
          const start = async () => onState(await install(state.key));
          if (latest && action === "Update") showUpdate(state.key, state.label, latest.version, start);
          else await start();
        }}
      />
      {active && <ProgressRow progress={progress!} />}
      {/* expanded, the bar sits under the download button instead */}
      {lepton && !expanded && <LeptonProgress />}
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
          {lepton && <LeptonRows lepton={lepton} onState={onState} />}
          {state.wallpaper && <WallpaperRow wallpaper={state.wallpaper} onState={onState} />}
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

/** Starts every update at once. The plugin's own is left out, since installing it stops the other downloads. */
function UpdateAllRow({
  state,
  apps,
  progress,
  onUpdate,
}: {
  state: State;
  apps: AppsState | null;
  progress: Record<string, Progress>;
  onUpdate: (keys: string[]) => void;
}) {
  const updates = [
    // not the components that were never installed
    ...ORDER.map((key) => state[key]).filter((c) => c.current && c.update_available && !c.latest_installed),
    // not an APK that isn't the one this plugin downloaded, which updating would replace
    ...(apps?.apps ?? [])
      .filter((a) => a.status === "current" && a.update_available)
      .map((a) => ({ key: a.key, label: a.name, busy: a.busy })),
  ];
  if (updates.length === 0) return null;
  const waiting = updates.filter((u) => !u.busy && !isActive(progress[u.key] ?? null));
  return (
    <PanelSectionRow>
      <ButtonItem
        layout="below"
        disabled={waiting.length === 0}
        description={(waiting.length ? waiting : updates).map((u) => u.label).join(", ")}
        onClick={() => onUpdate(waiting.map((u) => u.key))}
      >
        {waiting.length ? `Update all (${waiting.length})` : "Updating…"}
      </ButtonItem>
    </PanelSectionRow>
  );
}

function SelfUpdateRow({ state }: { state: SelfState }) {
  const [starting, setStarting] = useState(false);
  const { latest } = state;
  if (!state.update_available || !latest) return null;
  const update = async () => {
    setStarting(true);
    try {
      await installSelfUpdate(manifest.name, latest);
    } catch (e) {
      toaster.toast({ title: `${manifest.name} update failed`, body: String(e) });
    } finally {
      setStarting(false);
    }
  };
  return (
    <RowHeader
      label={manifest.name}
      status={`v${state.current} → v${latest.version} · notes`}
      onToggle={() => showUpdate("plugin", manifest.name, `v${latest.version}`, update)}
      progress={null}
      active={false}
      onCancel={() => {}}
      action="Update ●"
      actionDisabled={starting}
      // Decky asks to confirm, so the notes only open from the name
      onAction={update}
    />
  );
}

function Content() {
  const [state, setState] = useState<State | null>(null);
  const [apps, setApps] = useState<AppsState | null>(null);
  const [progress, setProgress] = useState<Record<string, Progress>>({});
  const [checking, setChecking] = useState(false);
  const [limitedUntil, setLimitedUntil] = useState<number | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [selfState, setSelfState] = useState<SelfState | null>(null);

  const mergeProgress = useCallback((items: { key: string; progress: Progress | null }[]) => {
    setProgress((prev) => {
      const next = { ...prev };
      for (const item of items) {
        if (item.progress) next[item.key] = item.progress;
      }
      return next;
    });
  }, []);

  const applyState = useCallback((s: State) => {
    setState(s);
    mergeProgress(Object.values(s));
  }, [mergeProgress]);

  const applyApps = useCallback((s: AppsState) => {
    setApps(s);
    mergeProgress(s.apps);
  }, [mergeProgress]);

  const refreshStatus = useCallback(() => {
    getGithubStatus()
      .then((s) => setLimitedUntil(s.rate_limited_until))
      .catch(() => {});
  }, []);

  const refresh = useCallback(() => {
    getState().then(applyState).catch(() => {});
    getAppsState().then(applyApps).catch(() => {});
    getSelfState().then(setSelfState).catch(() => {});
    refreshStatus();
  }, [applyState, applyApps, refreshStatus]);

  const runCheck = useCallback(async () => {
    setChecking(true);
    try {
      applyState(await checkUpdates());
      applyApps(await getAppsState());
      setSelfState(await getSelfState());
      lastCheck = Date.now();
    } finally {
      setChecking(false);
      refreshStatus();
    }
  }, [applyState, applyApps, refreshStatus]);

  // re-enable checking once the pause is over
  useEffect(() => {
    if (!limitedUntil) return;
    const timer = setTimeout(() => setLimitedUntil(null), Math.max(0, limitedUntil * 1000 - Date.now()) + 1000);
    return () => clearTimeout(timer);
  }, [limitedUntil]);

  const toggle = (key: string) => setExpanded((current) => (current === key ? null : key));

  useEffect(() => {
    refresh();
    if (Date.now() - lastCheck > CHECK_INTERVAL_MS) runCheck().catch(() => {});

    const onProgress = addEventListener<[string, Progress]>("dd_progress", (key, p) =>
      setProgress((prev) => ({ ...prev, [key]: p })),
    );
    const onChanged = addEventListener<[string]>("dd_state_changed", refresh);
    return () => {
      removeEventListener("dd_progress", onProgress);
      removeEventListener("dd_state_changed", onChanged);
    };
  }, [refresh, runCheck]);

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
          <ButtonItem
            layout="below"
            disabled={checking || !!limitedUntil}
            description={
              limitedUntil
                ? `GitHub rate limit reached. Checks resume at ${new Date(limitedUntil * 1000).toLocaleTimeString([], {
                    hour: "2-digit",
                    minute: "2-digit",
                  })}.`
                : undefined
            }
            onClick={runCheck}
          >
            {checking ? "Checking…" : "Check for updates"}
          </ButtonItem>
        </PanelSectionRow>
        <UpdateAllRow
          state={state}
          apps={apps}
          progress={progress}
          onUpdate={async (keys) => {
            applyState(await installAll(keys));
            applyApps(await getAppsState());
          }}
        />
        {selfState && <SelfUpdateRow state={selfState} />}
      </PanelSection>
      <PanelSection>
        {ORDER.map((key) => (
          <ComponentRow
            key={key}
            state={state[key]}
            progress={progress[key] ?? null}
            expanded={expanded === key}
            onToggle={() => toggle(key)}
            onState={applyState}
          />
        ))}
      </PanelSection>
      {apps && (
        <AppsSection state={apps} progress={progress} onState={applyApps} />
      )}
      <PanelSection>
        <div style={{ textAlign: "center", fontSize: "12px", opacity: 0.6 }}>{`${manifest.name} v${version}`}</div>
      </PanelSection>
    </>
  );
}

// The tested Lepton 14 build's download, while it runs
function LeptonProgress() {
  const [stage, setStage] = useState(downloadStage());
  useEffect(() => onDownloadStage(setStage), []);
  return stage ? <ProgressRow progress={stage} installing="Keeping the downloaded build" /> : null;
}

// Which Lepton 14 build the tool runs, and a download of the tested one when Steam does not have it
function LeptonRows({ lepton, onState }: { lepton: LeptonState; onState: (s: State) => void }) {
  const [stage, setStage] = useState(downloadStage());
  useEffect(() => onDownloadStage(setStage), []);
  const tested = lepton.tested!.version;
  const steam = lepton.steam?.version ?? "?";

  let build = `${tested} (tested)`;
  let description: string;
  switch (lepton.state) {
    case "kept":
      description = "Kept apart from Steam's install, so Steam's updates don't change it.";
      if (lepton.steam_untested) description += ` Steam has ${steam}, not yet tested.`;
      break;
    case "keeping":
      description = "Keeping a copy of Steam's install…";
      break;
    case "untested":
      build = `${steam} (untested)`;
      description = lepton.steam?.settled
        ? `Steam's Lepton 14 is not the tested ${tested}, so apps run it untested.`
        : "Steam is installing or updating Lepton 14.";
      break;
    default:
      build = "Not installed";
      description = `Lepton 14 (DCL-Armada) runs on Lepton 14 ${tested}.`;
  }
  const offerDownload = lepton.state === "untested" || lepton.state === "missing";

  return (
    <>
      <PanelSectionRow>
        <Field label="Lepton 14" bottomSeparator="none" description={lepton.error ?? description}>
          {build}
        </Field>
      </PanelSectionRow>
      {offerDownload && (
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            bottomSeparator="none"
            disabled={!!stage || lepton.busy}
            description={stage ? "Downloading through Steam…" : "Downloads it through Steam, about 500 MB."}
            onClick={() => downloadTestedLepton(lepton, onState)}
          >
            {`Get tested Lepton 14 ${tested}`}
          </ButtonItem>
        </PanelSectionRow>
      )}
      <LeptonProgress />
    </>
  );
}

const WALLPAPERS: Record<Wallpaper, string> = {
  lepton: "Lepton",
  armada: "Armada",
  steamos: "SteamOS",
  android: "Android",
};

function WallpaperRow({ wallpaper, onState }: { wallpaper: WallpaperState; onState: (s: State) => void }) {
  return (
    <PanelSectionRow>
      <DropdownItem
        label="Loading wallpaper"
        description="Shows while an Android app loads, from its next start."
        bottomSeparator="none"
        rgOptions={wallpaper.options.map((w) => ({ data: w, label: WALLPAPERS[w] }))}
        selectedOption={wallpaper.current}
        onChange={async (option) => {
          try {
            onState(await setLeptonWallpaper(option.data));
          } catch (e) {
            toaster.toast({ title: "Changing the wallpaper failed", body: String(e) });
          }
        }}
      />
    </PanelSectionRow>
  );
}

function promptInstalledRestart(keys: ComponentKey[]) {
  if (keys.length === 1) {
    promptSteamRestart(`${LABELS[keys[0]]} installed`, RESTART_HINT[keys[0]]!);
  } else {
    promptSteamRestart(
      `${keys.map((key) => LABELS[key]).join(" and ")} installed`,
      "Steam needs to restart before they show up in the compatibility tool list.",
    );
  }
}

export default definePlugin(() => {
  const restarts = restartQueue(
    (key): key is ComponentKey => key in RESTART_HINT,
    () => downloadStage() !== null,
    promptInstalledRestart,
  );
  // the tested Lepton 14 build downloads through Steam, so it holds the restart back too
  const stopDownloadStage = onDownloadStage(restarts.flush);

  // toasts and prompts live here so they still fire when the panel is closed mid-install
  const onProgress = addEventListener<[string, Progress]>("dd_progress", (key, p) => {
    restarts.progress(key, p.stage);
    if (!(key in LABELS)) return;
    const label = LABELS[key as ComponentKey];
    if (p.stage === "done" && !(key in RESTART_HINT)) {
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

  const onSelfUpdate = addEventListener<[string]>("dd_self_update_available", (latest) => {
    toaster.toast({ title: `${manifest.name} v${latest} available`, body: `Open ${manifest.name} to update it` });
  });

  const onAppDone = addEventListener<[string, string, Progress["stage"], ShortcutSpec | null]>(
    "dd_app_done",
    async (id, name, outcome, spec) => {
      if (outcome === "done" && spec) {
        if (await addToSteam(id, name, spec)) {
          toaster.toast({ title: `${name} added to Steam`, body: "Lepton installs it the first time it starts" });
        }
      } else if (outcome === "done") {
        toaster.toast({ title: `${name} downloaded`, body: "Lepton installs it the next time the app starts" });
      } else if (outcome === "error") {
        toaster.toast({ title: `${name} download failed`, body: `Open ${manifest.name} for details` });
      }
    },
  );

  const onAppUpdate = addEventListener<[string, string, string]>("dd_app_update_available", (_id, name, tag) => {
    toaster.toast({ title: `${name} ${tag} available`, body: `Open ${manifest.name} to update it` });
  });

  const onLeptonUntested = addEventListener<[string, string, boolean]>(
    "dd_lepton_untested",
    (steam, tested, kept) => {
      toaster.toast(
        kept
          ? { title: `Steam updated Lepton 14 to ${steam}`, body: `Apps keep running the tested ${tested}` }
          : { title: `Lepton 14 ${steam} is untested`, body: `Open ${manifest.name} to get the tested ${tested}` },
      );
    },
  );

  renameLeptonTool().catch((e) => console.error(`${manifest.name}: moving games to Lepton 14's new name failed`, e));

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
      stopDownloadStage();
      removeEventListener("dd_progress", onProgress);
      removeEventListener("dd_update_available", onUpdate);
      removeEventListener("dd_self_update_available", onSelfUpdate);
      removeEventListener("dd_app_done", onAppDone);
      removeEventListener("dd_app_update_available", onAppUpdate);
      removeEventListener("dd_lepton_untested", onLeptonUntested);
    },
  };
});
